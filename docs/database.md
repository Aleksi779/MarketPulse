# Database and Supabase

## Tables

| Table | Purpose |
| --- | --- |
| `users` | Account credentials, profile, Telegram chat ID |
| `monitoring_sources` | API, HTML, RSS, demo settings and schedule state |
| `products` | Current normalized product state tied to a source |
| `product_snapshots` | Append-only collected price, availability, and product observations |
| `change_events` | Fingerprinted price, availability, product, and source changes |
| `collection_jobs` | Collection execution history |
| `ai_reports` | Structured Gemini reports and evidence references |
| `notification_rules` | Event thresholds and channel preferences |
| `notifications` | In-app and Telegram delivery status |

`backend/app/db/models.py` is the SQLAlchemy source of truth. `backend/alembic/versions/0001_initial.py` creates the initial schema and enables PostgreSQL RLS. Apply migrations with `alembic upgrade head`; do not call `Base.metadata.create_all()` against a live Supabase project.

## Supabase connection

Set `SUPABASE_DATABASE_URL` on the backend. Use the Postgres URI from Supabase **Connect**, with TLS. For an always-on server, use the session pooler when direct database access is unavailable. Typical URI shape:

```text
postgresql://postgres.<project-ref>:<database-password>@<region>.pooler.supabase.com:5432/postgres?sslmode=require
```

Never commit this URI. Keep it in a local `.env` or deployment secret store. Do not use a browser anon key. The frontend only receives `NEXT_PUBLIC_API_BASE_URL`.

The migration revokes table/sequence grants from Supabase `anon` and `authenticated` API roles. App access goes through FastAPI's server-side database role and account-scoped API queries. RLS is enabled as a safe default; add role-specific policies and grants before exposing these tables directly to Supabase clients.

## Tenant and history rules

- API handlers query by `user_id` and verify source/product ownership before writes.
- Products are unique by `(source_id, product_url)`.
- Snapshots remain when products are edited or archived.
- Event fingerprints deduplicate identical transitions. Failure/recovery events include the collection job ID so later cycles remain visible.
- Demo source URLs use the reserved `.invalid` domain and cannot be fetched by HTTP collectors.

## Backups and retention

Snapshots, jobs, events, and notification rows grow over time. Set retention and backups for the monitoring volume, and preserve observations needed for charts or reports.
