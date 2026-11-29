"""Interweb / Context.dev tests — the live API is never called (wrapper is mocked)."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import interweb
from app.services import context_dev


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(interweb, "decode_token", lambda tok: {"sub": "u1"} if tok == "good" else None)
    app = FastAPI()
    app.include_router(interweb.router, prefix="/api/v1")
    return TestClient(app)


AUTH = {"Authorization": "Bearer good"}


def test_capture_requires_auth(client):
    assert client.post("/api/v1/interweb/capture", json={"url": "https://example.com"}).status_code == 401


def test_capture_returns_labelled_capture(client, monkeypatch):
    async def fake_capture(url, fresh=False):
        assert fresh is True
        return context_dev.PageCapture(
            url=url, title="Example", description=None, markdown="# Example",
            cache_status="miss", cache_age_ms=0, request_id="req_1",
        )

    monkeypatch.setattr(context_dev, "capture_page", fake_capture)
    r = client.post("/api/v1/interweb/capture", json={"url": "https://example.com", "fresh": True}, headers=AUTH)
    assert r.status_code == 200
    cap = r.json()["capture"]
    assert cap["source"] == "context.dev"
    assert cap["kind"] == "captured_markdown"
    assert cap["request_id"] == "req_1"


def test_capture_unconfigured_is_explicitly_unavailable(client, monkeypatch):
    async def boom(url, fresh=False):
        raise context_dev.ContextDevUnavailable("no key")

    monkeypatch.setattr(context_dev, "capture_page", boom)
    r = client.post("/api/v1/interweb/capture", json={"url": "https://example.com"}, headers=AUTH)
    assert r.status_code == 503
    assert r.json()["detail"]["state"] == "unavailable"


def test_capture_rejects_non_http_url(client):
    r = client.post("/api/v1/interweb/capture", json={"url": "file:///etc/passwd"}, headers=AUTH)
    assert r.status_code == 422


def test_search_maps_rate_limit(client, monkeypatch):
    async def limited(query, num_results=10):
        raise context_dev.ContextDevError("rate limited", status_code=429, request_id="req_2")

    monkeypatch.setattr(context_dev, "search_web", limited)
    r = client.post("/api/v1/interweb/search", json={"query": "jahorin"}, headers=AUTH)
    assert r.status_code == 429
    assert r.json()["detail"]["request_id"] == "req_2"


@pytest.mark.anyio
async def test_capture_page_shapes_sdk_response(monkeypatch):
    calls = {}

    async def fake_scrape(**kwargs):
        calls.update(kwargs)
        return SimpleNamespace(
            markdown=SimpleNamespace(success=True, data="# Hi", message=None, error_code=None),
            metadata=SimpleNamespace(canonical_url="https://example.com/", title="Hi", description="d"),
            cache_metadata=SimpleNamespace(status="hit", age_ms=5),
            request_id="req_3",
        )

    fake = SimpleNamespace(web=SimpleNamespace(scrape=fake_scrape))
    monkeypatch.setattr(context_dev, "_client", lambda: fake)
    cap = await context_dev.capture_page("https://example.com")
    assert calls["formats"] == {"markdown": True}
    assert "max_age_ms" not in calls
    assert cap.markdown == "# Hi" and cap.cache_status == "hit" and cap.url == "https://example.com/"


@pytest.mark.anyio
async def test_capture_page_empty_markdown_is_error_not_fabrication(monkeypatch):
    async def fake_scrape(**kwargs):
        return SimpleNamespace(
            markdown=SimpleNamespace(success=False, data=None, message="blocked", error_code="x"),
            metadata=None, cache_metadata=SimpleNamespace(status="miss", age_ms=0), request_id="req_4",
        )

    monkeypatch.setattr(context_dev, "_client", lambda: SimpleNamespace(web=SimpleNamespace(scrape=fake_scrape)))
    with pytest.raises(context_dev.ContextDevError) as e:
        await context_dev.capture_page("https://example.com")
    assert e.value.request_id == "req_4"
