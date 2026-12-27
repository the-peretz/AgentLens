import argparse
import os
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
from events import Event, Provider, insert_event
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

DEMO = "demo"


def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"],
        port=os.getenv("PGPORT", "5432"),
        dbname=os.environ["PGDATABASE"],
        user=os.environ["PGUSER"],
        password=os.getenv("PGPASSWORD") or Path(os.environ["PGPASSWORD_FILE"]).read_text().strip(),
        connect_timeout=5,
    )


def seed(db):
    for provider, model, tokens, times in (
        ("claude", "ember", 100, ("04T23:59:59", "06T08:30:00")),
        ("codex", "orbit", 200, ("05T00:00:00", "06T11:00:00")),
        ("cursor", "birch", None, ("05T14:45:00", "07T16:00:00")),
    ):
        for index, time in enumerate(times, 1):
            session = f"{provider}-{index}"
            start = datetime.fromisoformat(f"2026-01-{time}Z")
            base = {"version": 1, "provider": provider, "session_id": session, "model": model}
            insert_event(
                db,
                DEMO,
                "sample",
                Event(
                    **base,
                    event_type="session_start",
                    source_event_id=f"{session}-start",
                    occurred_at=start.isoformat(),
                ),
            )
            if tokens is not None:
                insert_event(
                    db,
                    DEMO,
                    "sample",
                    Event(
                        **base,
                        event_type="usage",
                        source_event_id=f"{session}-usage",
                        occurred_at=(start + timedelta(minutes=2)).isoformat(),
                        input_tokens=tokens,
                    ),
                )


def reset(db):
    db.execute("DELETE FROM events WHERE installation = %s", (DEMO,))
    seed(db)


def migrate(db):
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(173642)")
        db.execute("CREATE TABLE IF NOT EXISTS migrations (version integer PRIMARY KEY)")
        if db.execute("SELECT 1 FROM migrations WHERE version = 1").fetchone():
            return
        db.execute("""
            CREATE TABLE events (
                installation text NOT NULL, actor text NOT NULL,
                provider text NOT NULL, source_event_id text NOT NULL,
                version integer NOT NULL, session_id text NOT NULL,
                occurred_at timestamptz NOT NULL, event_type text NOT NULL,
                model text, input_tokens bigint CHECK (input_tokens >= 0),
                PRIMARY KEY (installation, actor, provider, source_event_id)
            )
        """)
        seed(db)
        db.execute("INSERT INTO migrations VALUES (1)")


@asynccontextmanager
async def lifespan(_):
    try:
        with connect() as db:
            migrate(db)
    except Exception as error:
        raise RuntimeError("AgentLens database initialization failed") from error
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/health")
def health():
    with connect() as db:
        db.execute("SELECT 1 FROM events LIMIT 1")
    return {"status": "ok"}


@app.get("/api/sessions")
def sessions(provider: Provider | None = None, start: date | None = None, end: date | None = None):
    if start and end and start > end:
        raise HTTPException(422, "Start date must be on or before end date")
    with connect() as db:
        rows = db.execute(
            """
            WITH sessions AS (
                SELECT actor, provider, session_id,
                       min(occurred_at) FILTER (WHERE event_type = 'session_start') AS started_at,
                       max(model) FILTER (WHERE event_type = 'session_start') AS model,
                       sum(input_tokens) AS tokens
                FROM events
                WHERE installation = %s AND provider = coalesce(%s, provider)
                GROUP BY actor, provider, session_id
            )
            SELECT session_id, provider, model, started_at, tokens
            FROM sessions
            WHERE (started_at AT TIME ZONE 'UTC')::date
                BETWEEN coalesce(%s, '-infinity'::date) AND coalesce(%s, 'infinity'::date)
            ORDER BY started_at, provider, session_id, actor
        """,
            (DEMO, provider, start, end),
        ).fetchall()
    return {
        "sessions": [
            {
                "id": session,
                "provider": name,
                "model": model,
                "started_at": timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "input_tokens": int(tokens) if tokens is not None else None,
            }
            for session, name, model, timestamp, tokens in rows
        ]
    }


if Path("/app/dist").is_dir():
    app.mount("/", StaticFiles(directory="/app/dist", html=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["seed", "reset"])
    args = parser.parse_args()
    with connect() as db:
        migrate(db)
        if args.command == "reset":
            reset(db)
        else:
            seed(db)
