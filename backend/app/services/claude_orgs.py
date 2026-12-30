import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClaudeOrg
from app.seats.service import lock_roster_imports


def upsert_claude_org(db: Session, org_uuid: str, team_name: str) -> None:
    try:
        parsed = uuid.UUID(org_uuid.strip())
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("org_uuid must be a canonical UUID") from exc
    org_uuid = str(parsed)
    lock_roster_imports(db)  # Held for the roster import that follows.
    row = db.get(ClaudeOrg, org_uuid)
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    if row is None:
        db.add(ClaudeOrg(org_uuid=org_uuid, team_name=team_name, updated_at=now))
    else:
        row.team_name = team_name
        row.updated_at = now


def org_names(db: Session) -> dict[str, str]:
    rows = db.execute(select(ClaudeOrg)).scalars().all()
    return {row.org_uuid: row.team_name for row in rows}
