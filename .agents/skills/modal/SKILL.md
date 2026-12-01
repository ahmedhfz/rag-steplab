---
name: modal
description: RAG StepLab Modal API/worker configuration, deployment planning, import/cache diagnostics and authorized operations. Use for backend/modal_app.py or Modal worker boundaries, not generic Python, GPU, sandbox or frontend work.
metadata:
  version: "1.5.4"
---

# RAG StepLab Modal

Modal CLI skill'inden repoya uyarlandı; `modal skills update` ile körlemesine ezme. SDK sürümünün tek kaynağı `backend/requirements.in`; API'yi kurulu CLI'nin `--version`/`--help` çıktısı ve [resmi doküman indeksi](https://modal.com/llms.txt) ile doğrula.

## Yüzeyler

- `backend/modal_app.py`: API/worker image'ları, resource profilleri, app/function kimlikleri, model Volume, remote smoke.
- `backend/app/`: parser, dispatch, pipeline; owner isolation/lifecycle/fencing sınırı `backend/AGENTS.md`'de.
- [Deployment runbook](../../../docs/deployment.md) ve `.github/workflows/release.yml`: gate'ler, manuel işlemler ve rollback'in kanonik kaynağı.

API image'a ağır worker bağımlılığı taşıma. Active `api_eu` ile legacy `api` rollback kimliğini karıştırma. Ölçüm olmadan CPU/bellek/cache optimizasyonu ekleme.

## Prosedür

1. Etkiyi belirle (API-only, worker/provider, migration); classifier ve release koşullarından hangi kontrollerin gerçekten koşacağını çıkar.
2. Backend testlerini hafif CI environment'ında koş; Modal config değişikliğinde `backend/tests/test_modal_configuration.py`. Local import/manifest doğrulaması uzaktaki image ya da provider başarısı değildir.
3. Deploy yalnız istenmiş ve yetkiliyse, runbook'taki test edilmiş SHA, `main` environment ve rolling stratejisiyle. Kod düzenleme yetkisi remote invocation/deploy yetkisi değildir.
4. Prefetch'i yalnız model/artifact değişikliği ya da cache eksikliği kanıtıyla, ayrı operasyon olarak değerlendir.
5. Deploy sonrası Modal tag/SHA, health/ready ve auth korumasını doğrula; worker/provider değişikliğinde remote import'u kontrol et. Gerçek parsing/provider doğrulaması için `rag-e2e-validation`.

Local test, Modal tag, remote import, API health ve hosted RAG sonuçlarını ayrı raporla; Vercel SHA eşleşmesi otomatik garanti değildir. Eksik credential, yanlış hedef/tag ya da kalıcı smoke hatasında başka environment'a geçme, yeniden deploy döngüsü başlatma. Credential değerleri ve ham provider/PDF içerikleri çıktıya taşınmaz. Uzak Modal çağrılarında mevcut `.aio()` kullanımını koru.
