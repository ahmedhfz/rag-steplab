# RAG StepLab Backend

FastAPI uygulaması `backend/app/`. RAG core, provider ve Modal worker akışı
`pipeline.py`, `parser.py`, `chunking.py`, `gemini.py`, `repository.py` ve
`backend/modal_app.py` içinde. Frontend UI ve migration history backend'in
değildir.

## Auth ve veri bütünlüğü

Endpoint'ler Supabase JWT'sinden çözülen kullanıcıyı kullanır. Belge,
pipeline, run ve artifact sorgu/yazımları `ScopedRepository` üzerinden
`owner_user_id` ile filtrelenir; başka kullanıcının verisi id ile erişilebilir
olmamalı. Async state API sözleşmesi `queued` → `running` →
`completed`/`failed`; iç `interrupted` durumu API'de `failed` olarak görünür.

## Worker ve RAG invariants

- Lease token/expiry ve fencing, stale worker'ın yeni sonucu ezmesini
  engeller; dispatch/renew/reconcile birlikte korunur.
- Provider structured output'u parse ve semantic validation'dan geçer.
  Citation geçerliliği yalnız citation ID'sinin çağrı context'inde olup
  olmadığını ölçer; model faithfulness kanıtı değildir.
- Gerekli upstream tamamlanmadan downstream run başlamaz; hata ve eksik
  lineage görünür, deterministik bir API sonucu olarak döner.

## OCR

Profil `app/ocr.py` içinde hash ile sabitlenir (CPU ONNX Runtime). Modelleri
request sırasında indirmeyin; `python -m app.ocr` yalnız hazırlık işlemidir.
Modal'da OCR dosyaları image içinde, Docling layout/table cache'i Volume'dadır.
`sourceOrigin/sourceRegions` native/OCR/mixed/unknown ve hücre geometrisini
taşır; confidence tanısal skordur, doğruluk olasılığı değil. Gerçek model
testi `RUN_OCR_REGRESSION=1 pytest tests/test_ocr_recognition.py`; hafif CI
bunu koşmaz.

## Bağımlılıklar

`requirements*.in` düzenlenir; `.txt` dosyaları hash'li lock'tur, elle
düzenlenmez (kökten `npm run python:lock`). `requirements-ci` hafif CI,
`requirements-worker` Docling/ML, `requirements` çalışma zamanı içindir; CI'ye
ağır worker paketi eklemeyin. Kurulum ve deploy: `backend/README.md`,
`docs/deployment.md`.
