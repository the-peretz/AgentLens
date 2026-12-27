import csv
import io

EXPECTED_HEADER = ["Name", "Email", "Role", "Status", "Seat Tier"]

CANONICAL_COLUMNS = ("role", "status", "seat_tier")
STATUS_ACTIVE = "active"


def canonical(value: str) -> str:
    return value.strip().lower()


class SeatCsvError(Exception):
    pass


def parse_members_csv(text: str) -> list[dict]:
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise SeatCsvError("empty file") from None
    if [h.strip() for h in header] != EXPECTED_HEADER:
        raise SeatCsvError(
            f"unexpected header {header!r}; expected {EXPECTED_HEADER!r}"
        )
    rows: list[dict] = []
    problems: list[str] = []
    for i, record in enumerate(reader, start=2):  # header is row 1
        if not record or all(not c.strip() for c in record):
            continue
        if len(record) != len(EXPECTED_HEADER):
            problems.append(f"row {i}: expected {len(EXPECTED_HEADER)} columns")
            continue
        name, email, role, status, seat_tier = (c.strip() for c in record)
        if not email or "@" not in email:
            problems.append(f"row {i}: missing or invalid email")
            continue
        rows.append(
            {
                "name": name,
                "email": email.lower(),
                "role": canonical(role),
                "status": canonical(status),
                "seat_tier": canonical(seat_tier),
            }
        )
    if problems:
        raise SeatCsvError("; ".join(problems))
    return rows
