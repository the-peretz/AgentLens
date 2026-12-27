import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Provider = Literal["claude", "codex", "cursor"]
Identifier = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[\w.:-]+$")]


class Event(BaseModel):
    """The subset of v1 metadata accepted by the local demo."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: int = Field(ge=1, le=1)
    provider: Provider
    source_event_id: Identifier
    session_id: Identifier
    occurred_at: datetime
    event_type: Literal["session_start", "usage", "tool_activity", "session_end"]
    model: Identifier | None = None
    input_tokens: int | None = Field(default=None, ge=0, le=2**63 - 1)

    @field_validator("occurred_at", mode="before")
    @classmethod
    def utc_time(cls, value):
        if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)", value
        ):
            raise ValueError("expected a UTC timestamp")
        return datetime.fromisoformat(value)

    @model_validator(mode="after")
    def usage_only(self):
        if self.input_tokens is not None and self.event_type != "usage":
            raise ValueError("input_tokens belongs on usage events")
        return self


def insert_event(db, installation: str, actor: str, event: Event):
    key = (installation, actor, event.provider, event.source_event_id)
    values = (
        event.version,
        event.session_id,
        event.occurred_at,
        event.event_type,
        event.model,
        event.input_tokens,
    )
    inserted = db.execute(
        """
        INSERT INTO events (installation, actor, provider, source_event_id,
                            version, session_id, occurred_at, event_type, model, input_tokens)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT DO NOTHING
    """,
        key + values,
    )
    if not inserted.rowcount:
        existing = db.execute(
            """
            SELECT version, session_id, occurred_at, event_type, model, input_tokens
            FROM events
            WHERE (installation, actor, provider, source_event_id) = (%s, %s, %s, %s)
        """,
            key,
        ).fetchone()
        if existing != values:
            raise ValueError("conflicting source event ID")
