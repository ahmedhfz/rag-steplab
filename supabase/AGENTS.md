# RAG StepLab Database

## Migration otoritesi

Şemanın tek otoritesi Supabase CLI ve `supabase/migrations/`; migration'lar
append-only. Alembic yalnız Git geçmişinde kaldı, aktif değildir; paralel bir
history başlatmayın.

Yeni migration ve yerel doğrulama:

```powershell
supabase migration new <name>
supabase start
supabase db reset --local --no-seed
supabase test db --local
supabase db lint --local --schema rag_lab --fail-on error
node scripts/check-migration-authority.mjs
```

Baseline/history repair yalnız belgelenmiş mevcut hosted state için
istisnadır; baseline migration'ı production DDL'ini yeniden çalıştırmak için
kullanmayın. Local state'in hosted ile aynı olduğunu varsaymayın. Production
`supabase db push --linked` yalnız release workflow'u ya da açık yetkiyle.

## Güvenlik modeli

`rag_lab` şeması private privilege sınırı ve backend `ScopedRepository`
içindeki `owner_user_id` filtreleriyle korunur, aktif RLS'ye dayanmaz
(`supabase/tests/database/01_schema.sql` documents RLS'nin kapalı olduğunu
doğrular). `anon`/`authenticated` erişimini genişletmeyin;
güvenlik modeli değişikliği ayrı tasarım ve yetki ister.

Ayrıntılı kararlar `docs/architecture/migrations.md`, deploy sırası
`docs/deployment.md`, CI/release karşılığı `.github/workflows/ci.yml` ve
`release.yml`.
