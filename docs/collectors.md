# Collectors and change detection

## API

Reads bounded JSON responses, follows configured field mappings, normalizes products, and validates public URLs. Headers, query parameters, and a 3–60 second timeout can be configured. Credentials are encrypted at rest.

## HTML

Extracts products from JSON-LD Product, OpenGraph/title metadata, and optional CSS selectors. Selector values may use `::attr(name)`. Set `render_js: true` for pages that need browser rendering; install Chromium with `python -m playwright install chromium`.

## RSS

Reads RSS/Atom and turns titles, links, summaries, and publication details into observations. Feed item links are validated before storage.

## Demo

Produces synthetic products and price movements. Records are marked simulated, use reserved `.invalid` URLs, and are excluded from Gemini event-analysis actions.

## Normalization and events

Prices are parsed as decimals with currency. Availability maps to `in_stock`, `out_of_stock`, `preorder`, or `unknown`. Collection compares the new observation with the preceding snapshot and records price, availability, product, or source-health events. Fingerprints deduplicate identical transitions; matching rules create in-app/Telegram notifications.

## Safety and operating guidance

- Monitor public sources you are allowed to access.
- SSRF validation rejects private, reserved, loopback, link-local, multicast, and unresolved destinations, and repeats checks for redirects/browser subrequests.
- HTTP response sizes and rendered request counts are bounded. Credentials are removed on cross-host redirects/requests.
- Source testing performs a real request but does not save product snapshots.
- JavaScript-rendered pages use more time/memory; prefer JSON APIs, JSON-LD, or static HTML when available.
