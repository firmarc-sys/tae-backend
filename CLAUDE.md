# tae-backend — agent notes

## Context.dev (Wepwawet / Interweb web capture)

- **Env var:** `CONTEXT_DEV_API_KEY` — a server-only secret. Locally it goes in `.env` (gitignored). In Cloud Run it is mounted from Secret Manager (`context-dev-api-key`, see `.env.example`). Never send it to UAE or any browser bundle. Rotate keys at https://www.context.dev/dashboard/api-keys.
  Optional: `CONTEXT_DEV_MAX_RETRIES` (default 2), `CONTEXT_DEV_TIMEOUT_SECONDS` (default 60).
- **SDK:** `context-dev` on PyPI (`from context.dev import AsyncContextDev`).
- **Wrapper module:** `app/services/context_dev.py` is the only place that builds a Context.dev client. Add new endpoints there and nowhere else.
- **Routes:** `app/api/v1/interweb.py`
  - `GET  /api/v1/interweb/status`: `configured` or `unavailable`
  - `POST /api/v1/interweb/capture` `{url, fresh?}`: Markdown capture of one page (needs a Bearer JWT)
  - `POST /api/v1/interweb/search` `{query, num_results?}`: ranked results (needs a Bearer JWT)
- **Endpoints in use:**
  - `POST /web/scrape`: https://docs.context.dev/api-reference/web-scraping/scrape (from 1 credit). `formats.markdown`, `main_content_only`; `fresh=true` sends `maxAgeMs: 0` (by default the cache can be up to 3 days old).
  - `POST /web/search`: https://docs.context.dev/api-reference/web-scraping/search (1 credit per 10 results, snippets only).
- **Retries:** the SDK retries 408/409/429/5xx with bounded backoff and honors `Retry-After`. Do not add another retry loop, and never retry 4xx validation errors.
- **Truth law:** a capture is labelled `kind: "captured_markdown"` with `source`, `cache_status` and `request_id`. It is never presented as the live embedded page. With no key, the API returns 503 `state: unavailable`. Empty Markdown raises an error rather than returning placeholder content.
- **Tests:** `tests/test_interweb_context_dev.py` mocks the wrapper and SDK. Tests must never hit the live API, because every call costs credits.
- Troubleshooting: https://docs.context.dev/optimization/troubleshooting. Report endpoint/doc mismatches with `POST /feedback` (0 credits) and include the `request_id`.
