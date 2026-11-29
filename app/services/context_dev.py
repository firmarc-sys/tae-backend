"""Context.dev wrapper — the single server-side boundary for Context.dev calls.

Every Context.dev request in tae-backend goes through this module. Routes and
services must not construct ``AsyncContextDev`` clients themselves, so the API
key, retry policy and result shaping stay in one place and tests can mock one
seam.

Endpoints used (docs are the source of truth for parameters):
- POST /web/scrape  https://docs.context.dev/api-reference/web-scraping/scrape
- POST /web/search  https://docs.context.dev/api-reference/web-scraping/search

Retries: the SDK retries 408/409/429/5xx with bounded exponential backoff and
honors ``Retry-After`` / ``retry-after-ms``. Validation errors (4xx) are never
retried. ``CONTEXT_DEV_MAX_RETRIES`` bounds the attempts.

Truth law: results are labelled as Context.dev captures (with cache status and
request_id). A capture is not the live embedded page, and absence of a key is
reported as ``unavailable`` — never as fabricated content.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any
from urllib.parse import urlparse

from context.dev import APIConnectionError as _APIConnectionError
from context.dev import APIStatusError as _APIStatusError
from context.dev import AsyncContextDev

from app.config import get_settings

SOURCE = "context.dev"


class ContextDevUnavailable(RuntimeError):
    """No API key configured — the capability is unavailable, not degraded."""


class ContextDevError(RuntimeError):
    """A Context.dev call failed after the SDK's bounded retries."""

    def __init__(self, message: str, *, status_code: int | None = None, request_id: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id


@dataclass
class PageCapture:
    url: str
    title: str | None
    description: str | None
    markdown: str
    cache_status: str
    cache_age_ms: int
    request_id: str
    source: str = SOURCE
    kind: str = "captured_markdown"  # never "live_embed"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SearchHit:
    title: str
    url: str
    description: str
    relevance: str


@dataclass
class SearchResults:
    query: str
    results: list[SearchHit]
    cache_status: str
    request_id: str
    credits_consumed: int | None = None
    source: str = SOURCE
    partial: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_configured() -> bool:
    return bool(get_settings().context_dev_api_key)


@lru_cache
def _client() -> AsyncContextDev:
    settings = get_settings()
    if not settings.context_dev_api_key:
        raise ContextDevUnavailable("CONTEXT_DEV_API_KEY is not configured")
    return AsyncContextDev(
        api_key=settings.context_dev_api_key,
        max_retries=settings.context_dev_max_retries,
        timeout=settings.context_dev_timeout_seconds,
    )


def validate_public_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("url must be an absolute http(s) URL")
    return parsed.geturl()


def _wrap_error(exc: Exception) -> ContextDevError:
    if isinstance(exc, _APIStatusError):
        rid = exc.response.headers.get("x-request-id") if exc.response is not None else None
        return ContextDevError(str(exc), status_code=exc.status_code, request_id=rid)
    return ContextDevError(str(exc))


async def capture_page(url: str, *, fresh: bool = False) -> PageCapture:
    """Scrape one URL to main-content Markdown + page metadata (from 1 credit)."""
    url = validate_public_url(url)
    kwargs: dict[str, Any] = {
        "url": url,
        "formats": {"markdown": True},
        "shared_params": {"main_content_only": True, "dismiss_cookies": True, "dismiss_popups": True},
        "tags": ["uae-interweb"],
    }
    if fresh:
        kwargs["max_age_ms"] = 0
    try:
        resp = await _client().web.scrape(**kwargs)
    except (_APIStatusError, _APIConnectionError) as exc:
        raise _wrap_error(exc) from exc

    md = resp.markdown
    if not md.success or not md.data:
        raise ContextDevError(
            md.message or md.error_code or "Context.dev returned no Markdown for this URL",
            request_id=resp.request_id,
        )
    meta = resp.metadata
    return PageCapture(
        url=(meta.canonical_url if meta and meta.canonical_url else url),
        title=meta.title if meta else None,
        description=meta.description if meta else None,
        markdown=md.data,
        cache_status=resp.cache_metadata.status,
        cache_age_ms=resp.cache_metadata.age_ms,
        request_id=resp.request_id,
    )


async def search_web(query: str, *, num_results: int = 10) -> SearchResults:
    """Ranked web search, snippets only (1 credit per 10 results)."""
    query = query.strip()
    if not query:
        raise ValueError("query must not be empty")
    num_results = max(1, min(int(num_results), 20))
    try:
        resp = await _client().web.search(query=query, num_results=num_results, tags=["uae-interweb"])
    except (_APIStatusError, _APIConnectionError) as exc:
        raise _wrap_error(exc) from exc

    return SearchResults(
        query=resp.query,
        results=[
            SearchHit(title=r.title, url=r.url, description=r.description, relevance=r.relevance)
            for r in resp.results
        ],
        cache_status=resp.cache_metadata.status,
        request_id=resp.request_id,
        credits_consumed=resp.key_metadata.credits_consumed if resp.key_metadata else None,
        partial=bool(resp.partial),
    )
