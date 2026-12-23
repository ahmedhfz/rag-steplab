"""Small, explicit Gemini adapter used by embedding and experiment stages."""

from __future__ import annotations

import json
import logging
import random
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from .config import Settings, get_settings, text_request_timeout_seconds
from .errors import ApiProblem


logger = logging.getLogger(__name__)

EMBEDDING_FORMAT_VERSION = "gemini-embedding-2-qa-prefix-v1"

RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
# A timeout already consumed the full request budget; retry it at most once
# (a switch to a fallback model after a timeout counts as that retry).
MAX_TIMEOUT_RETRIES = 1
# Invalid structured JSON is retried once. Together with the transport retry
# this bounds one structured call to (gemini_max_retries + 1) * 2 requests,
# whether or not a fallback model was used.
STRUCTURED_OUTPUT_ATTEMPTS = 2
MAX_RETRY_DELAY_SECONDS = 20.0
# Gemini counts every input of an embedding batch against a per-minute,
# per-model quota (the free tier allows 100 inputs/min for gemini-embedding-2)
# and its 429 names the wait until that window resets, up to a minute.
# Embedding calls wait that out instead of failing the whole run.
EMBEDDING_MAX_RETRY_DELAY_SECONDS = 65.0

# Provider diagnostics that are safe to log or persist: identifiers only, never
# the free-text message (it can quote prompt, document text or model output).
_PROVIDER_STATUS = re.compile(r"[A-Z][A-Z_]{0,39}")
_QUOTA_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_RETRY_DELAY = re.compile(r"(\d{1,6}(?:\.\d{1,9})?)s")

# The SDK/provider constrain the JSON shape, while pipeline code below still
# performs parsing and semantic validation for IDs, citations, and scores.
GENERATION_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "insufficientContext": {"type": "boolean"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "citationIds": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "citationIds"],
            },
        },
    },
    "required": ["insufficientContext", "segments"],
}

RERANK_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "orderedCandidateIds": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["orderedCandidateIds"],
}

JUDGE_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "faithfulness": {"type": "number"},
        "answerRelevance": {"type": "number"},
        "answerCorrectness": {"type": "number", "nullable": True},
        "claimResults": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["faithfulness", "answerRelevance"],
}


@dataclass(frozen=True)
class GeminiCallMetadata:
    configured_model: str
    # The model that produced the output (provider-reported version when
    # available, otherwise the requested model ID).
    effective_model: str | None = None
    # Set only when a text fallback produced the output: the model ID that
    # was requested instead of ``configured_model``.
    fallback_model: str | None = None


class GeminiCallFailed(ApiProblem):
    """A provider call that exhausted its retry/fallback budget.

    Public code is the existing ``gemini_<action>_failed`` contract, or
    ``gemini_quota_exhausted`` when the provider's quota resets later than any
    per-minute window. The message names the provider's HTTP code and status token when known, so a
    failed run row stays diagnosable after the worker logs expire;
    ``models_tried`` is diagnostic data for logs only.
    """

    def __init__(
        self,
        action: str,
        models_tried: Sequence[str] = (),
        cause: Exception | None = None,
        *,
        quota_exhausted: bool = False,
    ) -> None:
        provider = " ".join(
            str(value) for value in (_provider_code(cause), _provider_status(cause)) if value is not None
        )
        outcome = "quota exhausted" if quota_exhausted else "failed"
        message = f"Gemini {action} {outcome} (provider {provider})." if provider else f"Gemini {action} {outcome}."
        # A quota that does not reset within a minute is not "busy, try again
        # shortly": it gets its own code so the UI can say when to come back.
        code = "gemini_quota_exhausted" if quota_exhausted else f"gemini_{action}_failed"
        super().__init__(503, code, message)
        self.models_tried = tuple(models_tried)


def _provider_code(exc: Exception | None) -> int | None:
    value = getattr(exc, "status_code", getattr(exc, "code", None))
    if isinstance(value, bool):
        return None
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _provider_status(exc: Exception | None) -> str | None:
    status = getattr(exc, "status", None)
    return status if isinstance(status, str) and _PROVIDER_STATUS.fullmatch(status) else None


def _provider_error_details(exc: Exception) -> list[dict[str, Any]]:
    """``google.rpc`` detail objects of a Gemini error body (``APIError.details``)."""

    body = getattr(exc, "details", None)
    error = body.get("error") if isinstance(body, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    return [item for item in details if isinstance(item, dict)] if isinstance(details, list) else []


def _quota_id(exc: Exception) -> str | None:
    for item in _provider_error_details(exc):
        if str(item.get("@type", "")).endswith("google.rpc.QuotaFailure"):
            for violation in item.get("violations") or []:
                quota_id = violation.get("quotaId") if isinstance(violation, dict) else None
                if isinstance(quota_id, str) and _QUOTA_ID.fullmatch(quota_id):
                    return quota_id
    return None


def document_embedding_text(text: str, heading_path: Sequence[str] | None = None) -> str:
    title = " / ".join(part.strip() for part in (heading_path or []) if part.strip()) or "none"
    return f"title: {title} | text: {text}"


def query_embedding_text(query: str) -> str:
    return f"task: question answering | query: {query}"


class GeminiService:
    def __init__(self, settings: Settings | None = None, client: Any | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = client
        # Text models that failed transiently, or fallbacks that are unusable,
        # during this service's lifetime (one experiment run, or one
        # evaluation's judge). Later calls try the remaining models first
        # instead of waiting on an overloaded model again.
        self._degraded_models: set[str] = set()
        self._unusable_models: set[str] = set()

    @property
    def client(self) -> Any:
        if self._client is None:
            if not self.settings.gemini_api_key:
                raise ApiProblem(503, "gemini_not_configured", "Gemini is not configured.")
            try:
                from google import genai
                from google.genai import types

                self._client = genai.Client(
                    api_key=self.settings.gemini_api_key,
                    http_options=types.HttpOptions(
                        # SDK 3 varsayılanı `v1`; `-latest` ve bazı `-preview` modeller orada yok.
                        api_version="v1beta",
                        timeout=max(1, self.settings.gemini_timeout_seconds) * 1000,
                        # Retry tek yerde yönetilir; SDK varsayılanı ayarlanan
                        # deneme sayısını istemeden katlamamalıdır.
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            except ImportError as exc:  # pragma: no cover
                raise ApiProblem(503, "gemini_dependency_missing", "Gemini SDK is not installed.") from exc
            except Exception as exc:
                raise ApiProblem(503, "gemini_unavailable", "Gemini could not be initialised.") from exc
        return self._client

    @staticmethod
    def _status(exc: Exception) -> int | None:
        return _provider_code(exc)

    @staticmethod
    def _is_timeout(exc: Exception) -> bool:
        try:
            import httpx2

            if isinstance(exc, httpx2.TimeoutException):
                return True
        except ImportError:  # pragma: no cover - httpx2 ships with google-genai
            pass
        return isinstance(exc, TimeoutError)

    @staticmethod
    def _is_connection_error(exc: Exception) -> bool:
        try:
            import httpx2

            if isinstance(exc, (httpx2.ConnectError, httpx2.RemoteProtocolError, httpx2.ReadError)):
                return True
        except ImportError:  # pragma: no cover - httpx2 ships with google-genai
            pass
        return isinstance(exc, ConnectionError)

    @staticmethod
    def _retry_after_seconds(exc: Exception) -> float | None:
        headers = getattr(getattr(exc, "response", None), "headers", None)
        if headers:
            try:
                value = float(headers.get("retry-after") or headers.get("Retry-After"))
            except (TypeError, ValueError, AttributeError):
                value = None
            if value is not None and value >= 0:
                return value
        # Gemini sends no Retry-After header: the wait is google.rpc.RetryInfo
        # ("retryDelay": "27s") in the error body.
        for item in _provider_error_details(exc):
            if str(item.get("@type", "")).endswith("google.rpc.RetryInfo"):
                match = _RETRY_DELAY.fullmatch(str(item.get("retryDelay", "")))
                if match:
                    return float(match.group(1))
        return None

    def _retry_delay(self, exc: Exception, attempt: int, max_delay: float = MAX_RETRY_DELAY_SECONDS) -> float:
        status = self._status(exc)
        if status == 429:
            # Quota errors need real backoff; honour the provider hint first.
            hinted = self._retry_after_seconds(exc)
            base = hinted if hinted is not None else 1.0 * (2**attempt)
        else:
            base = 0.5 * (2**attempt)
        return min(max_delay, base + random.uniform(0, base * 0.25))

    def _log_failed_attempt(
        self,
        exc: Exception,
        *,
        action: str,
        model: str | None,
        attempt: int,
        attempts: int,
        retry_in: float | None,
    ) -> None:
        """One line per failed provider request: status, error class and quota, never message text."""

        hinted = self._retry_after_seconds(exc) if self._status(exc) == 429 else None
        logger.warning(
            "gemini_call_failed action=%s model=%s attempt=%d/%d status=%s provider_status=%s cause_type=%s "
            "quota_id=%s provider_retry_after=%s retry_in=%s",
            action,
            model,
            attempt + 1,
            attempts,
            self._status(exc),
            _provider_status(exc),
            type(exc).__name__,
            _quota_id(exc),
            f"{hinted:.1f}" if hinted is not None else None,
            f"{retry_in:.1f}" if retry_in is not None else None,
        )

    def _text_model_chain(self, configured: str) -> list[str]:
        """Configured model, then distinct usable fallbacks; healthy models lead."""

        fallbacks = (model for model in self.settings.gemini_text_fallback_models if model not in self._unusable_models)
        chain = list(dict.fromkeys([configured, *fallbacks]))
        return [model for model in chain if model not in self._degraded_models] + [
            model for model in chain if model in self._degraded_models
        ]

    def _text_request_options(self) -> dict[str, Any]:
        # Per-request override; the client-level timeout stays the embedding one.
        return {"http_options": {"timeout": text_request_timeout_seconds(self.settings) * 1000}}

    def _with_retry(
        self,
        function: Callable[[str | None], Any],
        *,
        action: str,
        text_model: str | None = None,
        max_retry_delay: float = MAX_RETRY_DELAY_SECONDS,
    ) -> tuple[Any, str | None]:
        """The only transport retry layer for provider calls.

        Retries retryable HTTP statuses, connection errors and (once) timeouts,
        with exponential backoff and jitter. A quota error (429) waits the
        provider's hint (``Retry-After`` or ``RetryInfo``) up to
        ``max_retry_delay``; when the provider asks for longer (e.g. a daily
        quota) the call fails at once instead of retrying into the same quota.
        ``function`` receives the model ID to request (``None`` when the
        caller fixes its own model) and the result is ``(response, model)``.
        Every failed request is logged with its HTTP code, provider status,
        error class and quota ID.

        ``text_model`` (generation, rerank and judge only; never embeddings)
        enables the fallback chain. A transient failure moves to the next
        model at once instead of backing off on an overloaded one; only a
        model that already failed in this call is retried, after backoff. The
        request count stays ``gemini_max_retries + 1`` either way. A
        non-retryable error (400/401/403/404 ...) from the configured model
        fails as before; from a fallback it only removes that fallback, so a
        retired fallback cannot turn a transient primary failure into a hard one.
        """

        chain: list[str | None] = list(self._text_model_chain(text_model)) if text_model else [None]
        attempts = max(0, self.settings.gemini_max_retries) + 1
        failed: set[str | None] = set()
        tried: list[str] = []
        timeouts = 0
        index = 0
        for attempt in range(attempts):
            model = chain[index]
            try:
                response = function(model)
            except ApiProblem:
                raise
            except Exception as exc:
                failed.add(model)
                if model is not None and model not in tried:
                    tried.append(model)
                timed_out = self._is_timeout(exc)
                timeouts += int(timed_out)
                transient = (
                    self._status(exc) in RETRYABLE_STATUS_CODES
                    or self._is_connection_error(exc)
                    or timed_out
                )
                unusable_fallback = not transient and model is not None and model != text_model
                if transient and model is not None:
                    self._degraded_models.add(model)
                if unusable_fallback:
                    logger.warning(
                        "gemini_fallback_unusable action=%s model=%s status=%s cause_type=%s",
                        action,
                        model,
                        self._status(exc),
                        type(exc).__name__,
                    )
                    self._unusable_models.add(str(model))
                give_up = (
                    attempt + 1 >= attempts
                    or (timed_out and timeouts > MAX_TIMEOUT_RETRIES)
                    or not (transient or unusable_fallback)
                )
                hinted = self._retry_after_seconds(exc) if self._status(exc) == 429 else None
                # Longer than a per-minute window: a daily (or longer) quota, whatever retry budget is left.
                quota_exhausted = hinted is not None and hinted > EMBEDDING_MAX_RETRY_DELAY_SECONDS
                if not give_up:
                    if transient:
                        index = min(index + 1, len(chain) - 1)
                    else:
                        chain.pop(index)
                        index = min(index, len(chain) - 1)
                retry_in: float | None = None
                if not give_up and chain[index] in failed:
                    if hinted is not None and hinted > max_retry_delay:
                        give_up = True
                    else:
                        retry_in = self._retry_delay(exc, attempt, max_retry_delay)
                self._log_failed_attempt(
                    exc, action=action, model=model, attempt=attempt, attempts=attempts, retry_in=retry_in
                )
                if give_up:
                    raise GeminiCallFailed(action, tried, exc, quota_exhausted=quota_exhausted) from exc
                if retry_in is not None:
                    time.sleep(retry_in)
                continue
            if model is not None and model != text_model:
                logger.warning(
                    "gemini_fallback_used action=%s configured_model=%s model=%s failed_models=%s",
                    action,
                    text_model,
                    model,
                    ",".join(tried) or None,
                )
            return response, model
        raise GeminiCallFailed(action, tried)

    @staticmethod
    def _embedding_values(response: Any) -> list[list[float]]:
        raw = getattr(response, "embeddings", response)
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            raw = [raw]
        result: list[list[float]] = []
        for item in raw:
            values = getattr(item, "values", item)
            if isinstance(values, dict):
                values = values.get("values", [])
            result.append([float(value) for value in (values or [])])
        return result

    @staticmethod
    def _effective_model(response: Any, configured: str) -> str | None:
        for name in ("model_version", "modelVersion", "model", "model_name", "modelName"):
            value = getattr(response, name, None)
            if value:
                return str(value)
            if isinstance(response, dict) and response.get(name):
                return str(response[name])
        return configured if configured and not configured.endswith("-latest") else None

    def embed_documents(self, texts: Sequence[str]) -> tuple[list[list[float]], GeminiCallMetadata]:
        model = self.settings.gemini_embedding_model
        dimensions = self.settings.gemini_embedding_dimensions
        if not texts:
            return [], GeminiCallMetadata(configured_model=model, effective_model=None)
        try:
            from google.genai import types
        except ImportError as exc:  # pragma: no cover - dependency is part of the API image
            raise ApiProblem(503, "gemini_dependency_missing", "Gemini SDK is not installed.") from exc

        # Gemini Embedding 2 returns one vector per Content object. A list of
        # independent Content values is therefore the real one-request batch;
        # passing a string or a list of text parts would aggregate the inputs.
        contents = [
            types.Content(parts=[types.Part.from_text(text=str(text))])
            for text in texts
        ]

        def call(_model: str | None) -> Any:
            config: dict[str, Any] = {"output_dimensionality": dimensions}
            return self.client.models.embed_content(model=model, contents=contents, config=config)

        # No fallback chain: another embedding model would silently change the
        # vector space and break lineage compatibility.
        response, _ = self._with_retry(call, action="embedding", max_retry_delay=EMBEDDING_MAX_RETRY_DELAY_SECONDS)
        response_values = self._embedding_values(response)
        if len(response_values) != len(contents) or any(len(values) != dimensions for values in response_values):
            raise ApiProblem(
                503,
                "gemini_embedding_invalid",
                "Gemini did not return one embedding per input with the configured dimension.",
            )
        return response_values, GeminiCallMetadata(
            configured_model=model,
            effective_model=self._effective_model(response, model),
        )

    def embed_query(self, query: str) -> tuple[list[float], GeminiCallMetadata]:
        values, metadata = self.embed_documents([query_embedding_text(query)])
        return values[0], metadata

    def count_tokens(self, model: str, contents: str) -> int | None:
        def call(_model: str | None) -> Any:
            return self.client.models.count_tokens(model=model, contents=contents)

        try:
            response, _ = self._with_retry(call, action="token_count")
        except ApiProblem:
            return None
        value = getattr(response, "total_tokens", None)
        return int(value) if value is not None else None

    @staticmethod
    def _response_text(response: Any) -> str:
        value = getattr(response, "text", response)
        return str(value or "").strip()

    @staticmethod
    def _hit_output_limit(response: Any) -> bool:
        for candidate in getattr(response, "candidates", None) or []:
            reason = getattr(candidate, "finish_reason", None)
            if str(getattr(reason, "name", reason) or "").upper().endswith("MAX_TOKENS"):
                return True
        return False

    def _structured_json(
        self,
        configured_model: str,
        prompt: str,
        request_config: dict[str, Any],
        *,
        action: str,
        error_code: str,
        error_message: str,
    ) -> tuple[Any, GeminiCallMetadata]:
        """One structured text call over the configured model's fallback chain.

        The returned metadata names the model that produced the parsed output.
        """

        config = {**request_config, **self._text_request_options()}

        def call(model: str | None) -> Any:
            return self.client.models.generate_content(model=model, contents=prompt, config=config)

        for attempt in range(STRUCTURED_OUTPUT_ATTEMPTS):
            response, requested = self._with_retry(call, action=action, text_model=configured_model)
            model = requested or configured_model
            try:
                value = json.loads(self._response_text(response))
            except (TypeError, ValueError) as exc:
                if self._hit_output_limit(response):
                    # The same token limit would truncate the JSON again.
                    raise ApiProblem(
                        503,
                        "gemini_output_truncated",
                        "Gemini stopped at the output token limit before completing structured output.",
                    ) from exc
                if attempt + 1 >= STRUCTURED_OUTPUT_ATTEMPTS:
                    raise ApiProblem(503, error_code, error_message) from exc
                continue
            return value, GeminiCallMetadata(
                configured_model=configured_model,
                effective_model=self._effective_model(response, model),
                fallback_model=model if model != configured_model else None,
            )
        raise ApiProblem(503, error_code, error_message)

    def generate_json(self, prompt: str, config: dict[str, Any] | None = None) -> tuple[dict[str, Any], GeminiCallMetadata]:
        request_config = {
            "response_mime_type": "application/json",
            "response_json_schema": GENERATION_RESPONSE_SCHEMA,
            **(config or {}),
        }
        value, metadata = self._structured_json(
            self.settings.gemini_generation_model,
            prompt,
            request_config,
            action="generation",
            error_code="gemini_invalid_json",
            error_message="Gemini returned invalid structured output.",
        )
        if not isinstance(value, dict):
            raise ApiProblem(503, "gemini_invalid_json", "Gemini returned invalid structured output.")
        return value, metadata

    def rerank(self, prompt: str) -> tuple[list[str], GeminiCallMetadata]:
        request_config = {
            "response_mime_type": "application/json",
            "response_json_schema": RERANK_RESPONSE_SCHEMA,
        }
        value, metadata = self._structured_json(
            self.settings.gemini_rerank_model,
            prompt,
            request_config,
            action="rerank",
            error_code="gemini_invalid_rerank",
            error_message="Gemini returned invalid reranking output.",
        )
        ids = value.get("orderedCandidateIds") if isinstance(value, dict) else value
        if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
            raise ApiProblem(503, "gemini_invalid_rerank", "Gemini returned invalid reranking output.")
        return ids, metadata

    def judge(self, prompt: str) -> tuple[dict[str, Any], GeminiCallMetadata]:
        request_config = {
            "response_mime_type": "application/json",
            "response_json_schema": JUDGE_RESPONSE_SCHEMA,
            # Scores should vary with the answer, not with sampling.
            "temperature": 0.0,
        }
        value, metadata = self._structured_json(
            self.settings.gemini_judge_model,
            prompt,
            request_config,
            action="judge",
            error_code="gemini_invalid_judge",
            error_message="Gemini returned invalid judge output.",
        )
        if not isinstance(value, dict):
            raise ApiProblem(503, "gemini_invalid_judge", "Gemini returned invalid judge output.")
        return value, metadata
