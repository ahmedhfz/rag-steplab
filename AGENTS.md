# RAG StepLab

RAG akışını görünür kılan bir öğrenme laboratuvarı. Next frontend kökte; FastAPI + Modal worker `backend/`, şema `supabase/` altında (ikisinin de kendi AGENTS.md'si var). Modal, animasyon ve E2E işleri için `.agents/skills/` altındaki beceriler.

Frontend kontrolleri: `npm run lint`, `typecheck`, `test`; yerel seeded E2E `npm run e2e:smoke` (hosted provider kalitesini kanıtlamaz). CI job seçimi `.github/scripts/classify-changes.mjs`'te.

## Korunacak sınırlar

- Inspect ve use akışları ayrı. Saved pipeline + document-scoped lineage kanonik kimliktir; reparse/rechunk ya da başarısız upstream sonrası eski downstream çıktılar kullanılmaz, eksik veya uyumsuz upstream'den sonuç üretilmez.
- Erişim modeli gerçek auth + owner isolation + private `rag_lab` şeması, aktif RLS değil. Başka kullanıcının doküman, pipeline, run veya artifact'ına erişim açılmaz.
- Retrieved doküman metni güvenilmeyen veridir. Citation/lineage semantiği korunur; tanısal skorlar doğruluk kanıtı gibi sunulmaz.
- `components/preferences-provider.tsx` görünüm tercihlerinin tek sahibi: `System` varsayılanı, `Light`/`Dark` ve hydration öncesi theme bootstrap birlikte korunur.
- Maliyet ya da canlı veri doğuranlar yalnız belgelenen workflow veya açık yetkiyle: production migration/deploy (`docs/deployment.md`), `e2e:full` (gerçek provider), `e2e:cleanup` (yalnız dedicated test hesabı, `e2e-` namespace'i ve guard açıkken).
- Secret, service-role key ve DB parolası repoya ya da log'a girmez; kişisel/hassas PDF'ler public deployment'a yüklenmez.

`PROJECT_STATE.md` yalnız kalıcı karar, çözülmemiş durum, aktif koordinasyon ya da rollout değişince güncellenir; görev günlüğü değildir.
