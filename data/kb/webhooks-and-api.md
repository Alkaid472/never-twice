# Lumen Billing — API, webhooks and rate limits

## API keys
- Each workspace has live and test API keys. Keys are tied to the plan that was active when the key
  was created; the plan limits are cached on the key.
- Keys can be rolled from Developers > API keys. Rolling creates a new key and keeps the old one
  valid for 24 hours.

## Rate limits
- Starter plan: 25 requests per second. Growth plan: 100 requests per second. Scale: 400.
- A 429 response includes the `Retry-After` header and the `X-Lumen-Limit` header with the limit
  that was applied.

## Webhooks
- Every webhook is signed with HMAC-SHA256 using the endpoint's signing secret, sent in the
  `Lumen-Signature` header as `t=<timestamp>,v1=<signature>`.
- The signed payload is `<timestamp>.<raw body>`. Use the raw request body, not a re-serialised JSON.
- Requests older than 5 minutes are rejected by the official SDKs (clock tolerance).
- Signing secrets can be rotated from Developers > Webhooks > Endpoint > Roll secret.

## Exports
- Data exports are available under Reports > Export as CSV.
- The synchronous export endpoint `/v1/exports` returns up to 10,000 rows.
- The asynchronous export endpoint `/v1/exports/async` has no row limit and emails a download link.
