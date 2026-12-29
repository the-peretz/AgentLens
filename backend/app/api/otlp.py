"""Authenticated OTLP/HTTP ingestion. IngestTokenMiddleware gates body access."""

import datetime as dt

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.db import get_engine
from app.models import NativeObservation
from app.otlp import JSON, PROTO, TooLarge, normalize
from app.services.diagnostics import record_export

router = APIRouter(prefix="/api/ingest/otlp/v1")


def _receive(signal: str, body: bytes, media: str, encoding: str) -> Response:
    settings = get_settings()
    now = dt.datetime.now(dt.UTC)
    rows = []
    rejected = 0
    error = None
    response: Response
    if media not in {PROTO, JSON} or encoding not in {"gzip", "identity"}:
        error = "unsupported"
        response = JSONResponse({"detail": "Unsupported OTLP encoding"}, status_code=415)
    else:
        try:
            rows, payload, rejected = normalize(
                signal,
                body,
                media,
                encoding == "gzip",
                settings.max_body_bytes,
                settings.retention_days,
            )
        except TooLarge:
            error = "too_large"
            response = JSONResponse({"detail": "OTLP batch too large"}, status_code=413)
        except ValueError:
            error = "malformed"
            response = JSONResponse({"detail": "Malformed OTLP export"}, status_code=400)
        else:
            response = Response(payload, media_type=media)

    with get_engine().begin() as conn:
        accepted = 0
        if rows:
            # A replay proves connectivity, but contributes no new measurements.
            stmt = insert(NativeObservation).on_conflict_do_nothing().returning(1)
            accepted = len(conn.execute(stmt, rows).all())
        record_export(conn, signal, now, settings.retention_days, accepted, rejected, error)
    return response


@router.post("/logs")
@router.post("/metrics")
@router.post("/traces")
async def export(request: Request) -> Response:
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    encoding = request.headers.get("content-encoding", "identity").lower()
    signal = request.url.path.rsplit("/", 1)[-1]
    return await run_in_threadpool(_receive, signal, await request.body(), media, encoding)
