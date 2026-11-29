"""Wepwawet / Interweb endpoints — server-side web capture via Context.dev.

Used when a site refuses to be embedded: the surface shows a labelled
Markdown capture (with source, cache status and request_id) instead of a fake
screenshot presented as live content.
"""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.security import decode_token
from app.services import context_dev

router = APIRouter(prefix="/interweb", tags=["interweb"])


class CaptureBody(BaseModel):
    url: str
    fresh: bool = False


class SearchBody(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    num_results: int = Field(default=10, ge=1, le=20)


def _require_auth(request: Request) -> dict:
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, detail="Authentication required")
    payload = decode_token(auth[7:])
    if not payload:
        raise HTTPException(401, detail="Invalid or expired token")
    return payload


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, context_dev.ContextDevUnavailable):
        return HTTPException(503, detail={"state": "unavailable", "reason": "Context.dev is not configured"})
    if isinstance(exc, ValueError):
        return HTTPException(422, detail=str(exc))
    if isinstance(exc, context_dev.ContextDevError):
        status = exc.status_code
        code = 429 if status == 429 else (422 if status in (400, 422) else 502)
        return HTTPException(code, detail={"state": "failed", "reason": str(exc), "request_id": exc.request_id})
    raise exc


@router.get("/status")
async def interweb_status():
    return {"provider": context_dev.SOURCE, "state": "configured" if context_dev.is_configured() else "unavailable"}


@router.post("/capture")
async def interweb_capture(body: CaptureBody, request: Request):
    _require_auth(request)
    try:
        capture = await context_dev.capture_page(body.url, fresh=body.fresh)
    except Exception as exc:  # noqa: BLE001 — translated to explicit states
        raise _translate(exc) from exc
    return {"ok": True, "capture": capture.to_dict()}


@router.post("/search")
async def interweb_search(body: SearchBody, request: Request):
    _require_auth(request)
    try:
        results = await context_dev.search_web(body.query, num_results=body.num_results)
    except Exception as exc:  # noqa: BLE001
        raise _translate(exc) from exc
    return {"ok": True, "search": results.to_dict()}
