"""Admin health from bounded arrival counters and retained measurement keys."""

import datetime as dt
from typing import cast

from sqlalchemy import Connection, Table, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import NativeObservation, OtlpDiagnostic
from app.retention import diagnostics_days
from app.services.operations import operations_summary

USAGE = ("input_tokens", "output_tokens", "cost_usd")
EXPECTED = {
    "logs": (*USAGE, "requests", "tool_calls"),
    "metrics": (*USAGE, "sessions"),
    "traces": (*USAGE, "requests", "tool_calls", "duration_ms"),
}
ERRORS = {
    "unsupported": "Use OTLP/HTTP JSON or protobuf with gzip or identity encoding.",
    "malformed": "Check the OTLP serializer and compression settings.",
    "too_large": "Reduce the export batch size.",
    "rejected": "Check Claude event names, UTC timestamps and delta metric temporality.",
}


def _start(now: dt.datetime, days: int) -> dt.date:
    return now.date() - dt.timedelta(days=diagnostics_days(days) - 1)


def record_export(
    conn: Connection,
    signal: str,
    now: dt.datetime,
    days: int,
    accepted: int,
    rejected: int,
    error: str | None,
) -> None:
    table = cast(Table, OtlpDiagnostic.__table__)
    conn.execute(delete(table).where(table.c.date < _start(now, days)))
    counts = {
        "exports": 1,
        "accepted": accepted,
        "rejected": rejected,
        "unsupported": int(error == "unsupported"),
        "malformed": int(error == "malformed"),
        "too_large": int(error == "too_large"),
    }
    stmt = insert(table).values(
        date=now.date(),
        signal=signal,
        last_received_at=now,
        last_accepted_at=now if accepted else None,
        **counts,
    )
    conn.execute(
        stmt.on_conflict_do_update(
            index_elements=[table.c.date, table.c.signal],
            set_={
                **{name: table.c[name] + stmt.excluded[name] for name in counts},
                **{
                    key: func.greatest(table.c[key], stmt.excluded[key])
                    for key in ("last_received_at", "last_accepted_at")
                },
            },
        )
    )


def _signals(db: Session, now: dt.datetime, first: dt.date, enabled: bool) -> list[dict]:
    counters = db.scalars(
        select(OtlpDiagnostic).where(OtlpDiagnostic.date.between(first, now.date()))
    ).all()
    # Key presence counts an explicit measured zero. Never infer missing values.
    obs = NativeObservation
    keys = sorted({key for fields in EXPECTED.values() for key in fields})
    fields = {
        row["signal"]: row
        for row in db.execute(
            select(
                obs.signal, *(func.bool_or(obs.measures.has_key(key)).label(key) for key in keys)
            )
            .where(obs.date.between(first, now.date()))
            .group_by(obs.signal)
        ).mappings()
    }

    result = []
    for signal, expected in EXPECTED.items():
        rows = [r for r in counters if r.signal == signal]
        received = max((r.last_received_at for r in rows), default=None)
        accepted = max((r.last_accepted_at for r in rows if r.last_accepted_at), default=None)
        counts = {
            key: sum(getattr(r, key) for r in rows) for key in ("exports", "accepted", *ERRORS)
        }
        observed = fields.get(signal)
        missing = [key for key in expected if observed is None or not observed[key]]
        issues = [action for key, action in ERRORS.items() if counts[key]]
        if accepted is None:
            status = "missing"
            if enabled:
                issues.append(f"Check the {signal} exporter and /api/ingest/otlp/v1/{signal}.")
        elif accepted < now - dt.timedelta(hours=24):
            status = "stale"
            issues.append("No new records in 24 hours. Check sender activity and delivery.")
        else:
            status = "fresh"
        if signal in fields and missing:
            issues.append("Check whether your client version exports the missing measures.")
        result.append(
            {
                "signal": signal,
                "status": status,
                **counts,
                "last_received_at": received,
                "last_accepted_at": accepted,
                "missing_fields": missing,
                "issues": issues,
            }
        )
    return result


def diagnostics_summary(db: Session, settings: Settings) -> dict:
    now = dt.datetime.now(dt.UTC)
    first = _start(now, settings.retention_days)
    enabled = bool(settings.otlp_bearer_token)
    configured = {
        "otlp": enabled,
        "ingest": bool(settings.ingest_bearer_token),
        "coralogix": bool(settings.coralogix_api_key),
        "retention_days": settings.retention_days,
    }
    signals = _signals(db, now, first, enabled)
    ops = operations_summary(db, now, settings.monthly_cli_budget_usd)
    ops.pop("budget")
    recent = bool(ops["collectors"]["recent"]) or any(s["status"] == "fresh" for s in signals)
    if ops["last_rollup"]:
        recent |= dt.date.fromisoformat(ops["last_rollup"]) >= now.date() - dt.timedelta(days=1)

    return {
        "workspace": {"org": settings.workspace_org, "team": settings.workspace_team},
        "configured": configured,
        "window_start": first,
        "steps": [
            {
                "title": "Confirm access",
                "complete": True,
                "action": "Verify your workspace and admin sign-in.",
            },
            {
                "title": "Connect a source",
                "complete": enabled
                or configured["ingest"]
                or configured["coralogix"]
                or recent
                or bool(ops["collectors"]["waiting"] or ops["collectors"]["stale"]),
                "action": "Configure an OTLP token, an import, or a collector.",
            },
            {
                "title": "Verify activity",
                "complete": recent,
                "action": "Send a sample export or run an import, then refresh.",
            },
        ],
        "signals": signals,
        "operations": ops,
    }
