---
name: rag-e2e-validation
description: RAG StepLab E2E profile/target selection and execution evidence for auth, critical flows, production React visuals or hosted full-RAG verification. Not for docs-only edits, standalone unit tests or inventory listing alone.
---

# RAG E2E Validation

Komutlar `package.json`, projeler `playwright.config.ts`, CI seçimi `.github/scripts/classify-changes.mjs` ve `.github/workflows/ci.yml`. Mevcut script'leri kullan; ayrı runner ya da fixture sistemi kurma.

| İstenen kanıt | Komut | Sınır |
| --- | --- | --- |
| Dar UI/contract akışı | `npm run e2e:smoke -- <spec>` | Seeded API, gerçek dedicated auth |
| Kritik akışlar | `npm run e2e:critical` | Seeded kritik alt küme |
| Auth değişikliği | `npm run e2e:auth` | Gerçek auth işlemleri |
| React görsel regresyonu | `npm run e2e:visual:production` | Seeded API; [visual runbook](../../../docs/production-visual-regression.md) |
| Gerçek provider pipeline | `npm run e2e:full` | Hosted veri ve provider maliyeti, tek worker |

Küçük UI değişikliği full-RAG gerektirmez. Seeded/visual başarı gerçek Docling, Gemini ya da corpus kalitesi kanıtı değildir. Görsel baseline yalnız bilinçli tasarım değişikliğinde güncellenir, testi geçirmek için değil.

## Hedef ve hazırlık

- Yerel, Preview ve production hedefini `E2E_BASE_URL`, `E2E_API_BASE_URL`, Supabase hedefi ve test hesabıyla birlikte seç; localhost frontend hosted API/auth kullanabilir.
- `e2e:bootstrap` ve `e2e:user` dış kullanıcı state'ini değiştirebilir; hedef ve yetkiyi önceden doğrula. Credential değerlerini loglama; `VERCEL_AUTOMATION_BYPASS_SECRET`'ı URL ya da trace'e koyma.
- Deployment doğrulamasında SHA ile hedef URL ilişkisini doğrula. Manual Heavy validation non-full profiller için exact Vercel deployment arar; full-RAG sabit production URL kullanır. Seçili ref canlı SHA kanıtı değildir.
- Auth state ve raporlar `output/playwright/` altında kalır; `.auth/` artifact paylaşımına girmez.

## Hosted full-RAG

Yalnız mevcut hedef/işlem yetkisiyle. Cleanup guard'ı (`scripts/e2e.mjs`) production hedef beyanı, `E2E_ALLOW_PRODUCTION_CLEANUP=true`, dedicated `test_account` marker'ı ve owner API'sini birlikte ister; `E2E_TARGET=test` yalnız loopback ya da `E2E_TEST_HOSTS`. `e2e:cleanup` yalnız `e2e-<E2E_RUN_ID>-` önekli, `-- --stale-hours N` yalnız N saatten eski `e2e-` dokümanlarını siler. Guard'ı aşma, service-role ile genel silme ekleme.

Sıra: namespaced cleanup → tek-worker full-RAG → başarısızlıkta da namespaced cleanup. Guard ya da cleanup başarısızsa kapsamı büyütmeden kalan durumu raporla. Her full testin kendi verisini sildiğini varsayma.

Rapor: profil/spec, hedef, doğrulanabildiyse SHA, sonuç, artifact yeri; hosted koşuda cleanup sonucu. Yerel/mock sonucu canlı başarı olarak sunma.
