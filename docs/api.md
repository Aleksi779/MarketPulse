# API outline

OpenAPI: `GET /openapi.json` · Swagger: `GET /docs`. Routes are under `/api/v1`. The browser receives a signed HttpOnly `marketpulse_access_token`; API clients may also send a bearer token. Passwords are never returned.

| Area | Routes |
| --- | --- |
| Auth | `POST /auth/register`, `/auth/login`, `/auth/logout`, `GET /auth/me` |
| Sources | `GET/POST /sources`, `GET/PUT/DELETE /sources/{id}`, `POST /sources/{id}/test`, `/collect`, `GET /sources/{id}/jobs` |
| Products | `GET/POST /products`, `GET/PUT/DELETE /products/{id}`, `GET /products/{id}/history`, `/events` |
| Events | `GET /events`, `GET /events/{id}`, `POST /events/{id}/analyze` |
| Analytics | `GET /analytics/overview`, `/price-movements`, `/source-performance`, `/report.csv` |
| AI reports | `POST /ai/reports/generate`, `GET /ai/reports`, `GET /ai/reports/{id}` |
| Notifications | `GET /notifications`, `PATCH /notifications/{id}/read`, `GET/POST /notification-rules`, `PUT/DELETE /notification-rules/{id}` |
| System | `GET /settings/telegram`, `PUT /settings/telegram`, `POST /settings/telegram/test`, `GET /health`, `/health/detailed`, `/system/jobs`, `/system/logs` |

List routes accept bounded `limit` and `offset`. CSV export neutralizes formula-leading cells and caps export at 10,000 events.

## Source creation example

```json
{
  "name": "Public catalog API",
  "url": "https://shop.example/api/products",
  "source_type": "api",
  "monitoring_interval": 60,
  "configuration": {
    "headers": {"Authorization": "Bearer replace-me"},
    "field_mapping": {"items": "products", "name": "title", "price": "price", "currency": "currency", "availability": "availability", "url": "url"}
  }
}
```

Sensitive values are encrypted at rest and masked on reads. Submit the mask for an unchanged field when updating a source.
