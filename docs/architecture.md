# Architecture

```text
Next.js dashboard ── HttpOnly session cookie ── FastAPI API ─── Gemini (optional)
                                                   │               ▲
                                                   ▼               │ evidence
                                      PostgreSQL / Supabase         │
                                                   ▲               │
                                      collection service ──────────┘
                                                   ▲
                                 APScheduler (single process)
                                                   │
                              API / HTML / RSS / demo collectors
                                                   │
                               events / in-app / Telegram alerts
```

## Boundaries

- The browser communicates with the API and never connects to PostgreSQL directly.
- Accounts own their sources, products, snapshots, events, collection jobs, AI reports, notification rules, and notifications. API queries are scoped by the authenticated user ID.
- Source credentials are encrypted before storage in JSON configuration. API reads mask credentials. A key derived from `SECRET_KEY` protects these values; rotate the key only with a planned re-encryption.
- Collection results are normalized. Successful collection adds immutable snapshots, updates current product state, records changes, and queues matching notifications.
- Gemini reads saved evidence and returns structured JSON. It does not drive collection or overwrite observations.
- Demo observations/reports carry `is_demo` and are labeled in the UI.

## Reliability and deployment

- The process-local scheduler checks due sources every 30 seconds and avoids overlapping a source job. Enable it on one API process only.
- HTTP collectors use timeouts, bounded retries, redirect checks, and response-size limits. Failures become persisted jobs with a category and bounded message.
- SQLAlchemy uses async PostgreSQL connections. Supabase connections require TLS and disable asyncpg's statement cache for pooler compatibility.
- Run schema changes with Alembic before serving traffic; the app does not create schemas on startup.
- Production should terminate HTTPS at a trusted proxy, configure exact CORS origins, use a strong signing key, restrict database access, and use managed secrets.

## Limits

- Multi-replica scheduling needs a dedicated worker/queue or database lock.
- Playwright is optional. Its collector limits requests, blocks images/media/fonts, and checks every HTTP(S) destination; use it for public pages only.
- This starter does not implement payments, customer accounts, or vendor-specific scraping adapters.
