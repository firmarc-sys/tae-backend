# tae-backend — agent notes

## Context.dev (Wepwawet / Interweb web capture)

- **Env var:** `CONTEXT_DEV_API_KEY` — a server-only secret. Provide it through the deployment target's secret store. The owner stated (2026-12-02) that Cloud Run is not in use, and the actual target is not recorded here. Locally, use a gitignored `.env`. Never send it to UAE or any browser bundle, and never write a key value into source, logs, screenshots, commits or docs.
- **Credential status (2026-12-01):** the first key was exposed in a chat transcript and is treated as **compromised**. It was removed from the local env and appears in no commit. A replacement key was saved as this cloud environment's network secret (proxy-injected) and one live scrape succeeded (see `CONTEXT_DEV_LIVE_PROOF.json`). The owner reported (2026-12-01) that the exposed key is disabled and a new key was created (owner-attested, not independently tested). Remaining: provision the new key in the production deployment's secret store (target unconfirmed; not Cloud Run). Without a key the routes correctly report `unavailable`.
- **Cloud sessions:** a key saved through the session's credential form is injected by the network proxy for `api.context.dev`. In that case the SDK can be given a placeholder `CONTEXT_DEV_API_KEY`, and the proxy supplies the real header.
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
