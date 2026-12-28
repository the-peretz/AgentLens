"""Authenticated OTLP/HTTP ingestion. IngestTokenMiddleware gates body access."""

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.db import get_engine
from app.models import NativeObservation
from app.otlp import JSON, PROTO, TooLarge, normalize

router = APIRouter(prefix="/api/ingest/otlp/v1")


def _receive(signal: str, body: bytes, media: str, compressed: bool) -> Response:
    settings = get_settings()
    try:
        rows, payload = normalize(
            signal, body, media, compressed, settings.max_body_bytes, settings.retention_days
        )
    except TooLarge:
        return JSONResponse({"detail": "OTLP batch too large"}, status_code=413)
    except ValueError:
        return JSONResponse({"detail": "Malformed OTLP export"}, status_code=400)
    if rows:
        with get_engine().begin() as conn:
            conn.execute(insert(NativeObservation).on_conflict_do_nothing(), rows)
    return Response(payload, media_type=media)


@router.post("/logs")
@router.post("/metrics")
@router.post("/traces")
async def export(request: Request) -> Response:
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    encoding = request.headers.get("content-encoding", "identity").lower()
    if media not in {PROTO, JSON} or encoding not in {"gzip", "identity"}:
        return JSONResponse({"detail": "Unsupported OTLP encoding"}, status_code=415)
    signal = request.url.path.rsplit("/", 1)[-1]
    return await run_in_threadpool(
        _receive, signal, await request.body(), media, encoding == "gzip"
    )
