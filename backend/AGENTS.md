# RAG StepLab Backend

FastAPI uygulaması `backend/app/`; Modal worker `backend/modal_app.py`.

## Auth ve veri bütünlüğü

Endpoint'ler Supabase JWT'sinden çözülen kullanıcıyı kullanır. Belge, pipeline, run ve artifact sorgu/yazımları `ScopedRepository` üzerinden `owner_user_id` ile filtrelenir; başka kullanıcının verisi id ile erişilebilir olmamalı. Async state API sözleşmesi `queued` → `running` → `completed`/`failed`; iç `interrupted` durumu API'de `failed` görünür.

## Worker ve RAG invariants

- Lease token/expiry ve fencing stale worker'ın yeni sonucu ezmesini engeller; dispatch/renew/reconcile birlikte korunur.
- Provider structured output'u parse ve semantic validation'dan geçer. Citation geçerliliği yalnız ID'nin çağrı context'inde olup olmadığını ölçer; faithfulness kanıtı değildir.
- Gerekli upstream tamamlanmadan downstream run başlamaz; hata ve eksik lineage deterministik API sonucu olarak döner.

## OCR

Profil `app/ocr.py`'de hash ile sabit (CPU ONNX Runtime). Modeller request sırasında indirilmez; `python -m app.ocr` yalnız hazırlık. Modal'da OCR dosyaları image içinde, Docling layout/table cache'i Volume'da. Confidence tanısal skordur, doğruluk olasılığı değil. Gerçek model testi `RUN_OCR_REGRESSION=1 pytest tests/test_ocr_recognition.py`; hafif CI bunu koşmaz.

## Bağımlılıklar

`requirements*.in` düzenlenir; `.txt` dosyaları hash'li lock'tur, elle düzenlenmez (kökten `npm run python:lock`). `requirements-ci` hafif CI, `requirements-worker` Docling/ML, `requirements` çalışma zamanı; `pyproject.toml` `[tool.uv]` Docling'in üst sınırını aşan güvenlik tabanları (Dependabot yalnız oradan okur), bu yüzden worker/dev lock'ları `--no-deps` ile kurulur; CI'ye ağır worker paketi eklenmez.
