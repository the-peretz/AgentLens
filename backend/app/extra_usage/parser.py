import csv
import datetime as dt
import io
from collections import Counter

REQUIRED_COLUMNS = [
    "Name",
    "Email",
    "Role",
    "Seat Tier",
    "Last Active",
    "Days Active",
    "Chats",
    "Messages",
    "Projects Created",
    "Projects Used",
    "Pull Requests",
    "Code sessions",
    "File Edits",
    "Cowork Sessions",
    "Cowork Messages",
    "Artifacts Created",
    "Estimated Spend (USD)",
]



def _canonical(value: str) -> str:
    return value.strip().lower()


class ExtraUsageCsvError(Exception):
    pass


def parse_extra_usage_csv(text: str) -> list[dict]:
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise ExtraUsageCsvError("empty file") from None
    stripped_header = [h.strip() for h in header]

    duplicates = [name for name, count in Counter(stripped_header).items() if count > 1]
    if duplicates:
        raise ExtraUsageCsvError(
            f"header has duplicate column(s): {sorted(duplicates)!r}"
        )

    header_set = set(stripped_header)
    missing = [c for c in REQUIRED_COLUMNS if c not in header_set]
    if missing:
        raise ExtraUsageCsvError(
            f"header is missing required column(s): {missing!r}"
        )

    idx = {name: i for i, name in enumerate(stripped_header)}

    rows: list[dict] = []
    problems: list[str] = []
    for i, record in enumerate(reader, start=2):  # header is row 1
        if not record or all(not c.strip() for c in record):
            continue
        if len(record) != len(stripped_header):
            problems.append(f"row {i}: expected {len(stripped_header)} columns")
            continue

        def field(column: str, _record: list[str] = record) -> str:
            return _record[idx[column]].strip()

        name = field("Name")
        email = field("Email")
        role = field("Role")
        seat_tier = field("Seat Tier")
        last_active = field("Last Active")
        days_active = field("Days Active")
        chats = field("Chats")
        messages = field("Messages")
        projects_created = field("Projects Created")
        projects_used = field("Projects Used")
        pull_requests = field("Pull Requests")
        code_sessions = field("Code sessions")
        file_edits = field("File Edits")
        cowork_sessions = field("Cowork Sessions")
        cowork_messages = field("Cowork Messages")
        artifacts_created = field("Artifacts Created")
        spend = field("Estimated Spend (USD)")

        if not email or "@" not in email:
            problems.append(f"row {i}: missing or invalid email")
            continue
        try:
            parsed_last_active = (
                dt.date.fromisoformat(last_active) if last_active else None
            )
            counters = [
                int(value or "0")
                for value in (
                    days_active,
                    chats,
                    messages,
                    projects_created,
                    projects_used,
                    pull_requests,
                    code_sessions,
                    file_edits,
                    cowork_sessions,
                    cowork_messages,
                    artifacts_created,
                )
            ]
            spend_usd = float(spend or "0")
        except ValueError:
            problems.append(f"row {i}: malformed numeric or date value")
            continue
        rows.append(
            {
                "name": name,
                "email": email.lower(),
                "role": _canonical(role),
                "seat_tier": _canonical(seat_tier),
                "last_active": parsed_last_active,
                "days_active": counters[0],
                "chats": counters[1],
                "messages": counters[2],
                "projects_created": counters[3],
                "projects_used": counters[4],
                "pull_requests": counters[5],
                "code_sessions": counters[6],
                "file_edits": counters[7],
                "cowork_sessions": counters[8],
                "cowork_messages": counters[9],
                "artifacts_created": counters[10],
                "spend_usd": spend_usd,
            }
        )
    if problems:
        raise ExtraUsageCsvError("; ".join(problems))
    return rows
