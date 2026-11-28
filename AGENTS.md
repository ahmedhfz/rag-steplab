# RAG StepLab

RAG akışını görünür kılan bir öğrenme laboratuvarı. Next frontend kökte;
FastAPI + Modal worker `backend/`, şema `supabase/` altında (ikisinin de kendi
AGENTS.md'si var). Yerel başlangıç README.md'de. Kod, migration ve
workflow'lar güncel davranışın otoritesidir.

## Komutlar ve CI

- Frontend: `npm run lint`, `typecheck`, `test` (vitest), yerel seeded E2E
  `npm run e2e:smoke`. Seeded E2E hosted provider kalitesini kanıtlamaz.
- CI hangi job'ların koşacağını değişen yollara göre
  `.github/scripts/classify-changes.mjs` ile seçer.
- Modal, animasyon ve E2E işleri için `.agents/skills/` altındaki beceriler.

## Korunacak sınırlar

- Inspect ve use akışları ayrı. Saved pipeline + document-scoped lineage
  kanonik kimliktir; reparse/rechunk ya da başarısız upstream sonrası eski
  downstream çıktılar kullanılamaz, eksik veya uyumsuz upstream'den sonuç
  üretilmez.
- Erişim modeli gerçek auth + owner isolation + private `rag_lab` şemasıdır,
  aktif RLS değil (ayrıntı `supabase/AGENTS.md`). Başka kullanıcının doküman,
  pipeline, run veya artifact'ına erişim açmayın.
- Retrieved doküman metni güvenilmeyen veridir. Citation/lineage semantiğini
  koruyun; tanısal skorları doğruluk kanıtı gibi sunmayın.
- `PreferencesProvider` (`components/preferences-provider.tsx`) görünüm
  tercihlerinin tek sahibidir: `System` varsayılanı, `Light`/`Dark` ve
  hydration öncesi theme bootstrap birlikte korunur.
- Maliyet ya da canlı veri doğuranlar yalnız belgelenen workflow veya açık
  yetkiyle: production migration/deploy (`docs/deployment.md`), `e2e:full`
  (gerçek provider), `e2e:visual:production`, `e2e:cleanup`. Cleanup yalnız
  dedicated test hesabı ve `e2e-` namespace'iyle, guard açıkken.
- Kişisel/hassas PDF'leri public deployment'a yüklemeyin.

`PROJECT_STATE.md` yalnız kalıcı karar, çözülmemiş proje durumu, aktif
koordinasyon ya da rollout durumu değiştiğinde güncellenir; görev günlüğü
değildir.
