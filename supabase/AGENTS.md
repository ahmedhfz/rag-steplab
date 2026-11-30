# RAG StepLab Database

Şemanın tek otoritesi Supabase CLI ve `supabase/migrations/`; migration'lar append-only. Alembic yalnız Git geçmişinde kaldı; paralel history başlatılmaz.

```powershell
supabase migration new <name>
supabase start
supabase db reset --local --no-seed
supabase test db --local
supabase db lint --local --schema rag_lab --fail-on error
node scripts/check-migration-authority.mjs
```

Baseline/history repair yalnız belgelenmiş mevcut hosted state için istisnadır; baseline migration production DDL'ini yeniden çalıştırmak için kullanılmaz. Local state'in hosted ile aynı olduğu varsayılmaz. Production `supabase db push --linked` yalnız release workflow'u ya da açık yetkiyle.

`rag_lab` private privilege sınırı ve backend `ScopedRepository` `owner_user_id` filtreleriyle korunur, RLS kapalı (`supabase/tests/database/01_schema.sql` doğrular). `anon`/`authenticated` erişimi genişletilmez; güvenlik modeli değişikliği ayrı tasarım ve yetki ister. Ayrıntı `docs/architecture/migrations.md`, deploy sırası `docs/deployment.md`.
