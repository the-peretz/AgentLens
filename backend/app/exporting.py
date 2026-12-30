"""Format-agnostic serialization primitives for `/api/export/*`.

No DB, no HTTP — pure functions over `list[dict]` rows so they can be tested
exhaustively without fixtures and reused by every export route (binding
decision 4 in the plan 3 integrations doc).

Column selection and row-to-value semantics (shared by both `csv_stream` and
`json_stream`):
- `columns` controls which dict keys are emitted, and their order.
- A row missing a declared column key entirely is treated exactly like a row
  where that key is present with value `None` — an empty CSV field / a JSON
  `null`. Callers must not need to pre-fill every key on every row.
- `None` -> empty CSV field, JSON `null`.
- Numbers are rendered via `str()` — never `format(n, ",")` — so there are
  never thousands separators or currency symbols in the output. Floats are
  the one exception: CSV renders them in fixed notation (see `_plain_float`)
  because `str(1e-07)` produces `"1e-07"`, which a spreadsheet imports as
  text and silently drops from a `SUM()`. JSON keeps native numbers.
- Spreadsheets may evaluate a text cell as a formula when its first character
  after any whitespace is `=`, `+`, `-`, `@` or a full-width form of these, or
  when it starts with a tab, CR or LF. A column marked `spreadsheet_safe` (the
  dashboard downloads) puts an apostrophe in front of such text in CSV; numbers
  are never changed. Unmarked columns (scripts) keep exact values, as does
  JSON; see docs/self-hosting.md. DataTable.tsx applies the same rule.
- `bool`/`dict`/`list` values have no sensible RFC 4180 representation, so
  CSV falls back to `str(value)` (`"True"`/`"False"`, or Python's `str()` of
  the collection). JSON keeps the native type untouched.
"""

import csv
import datetime as dt
import io
import json
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal


@dataclass(frozen=True)
class Column:
    key: str
    header: str | None = None
    spreadsheet_safe: bool = False


# The last four are the full-width forms of = + - @.
_FORMULA_START = re.compile(r"[\t\r\n]|[\s\ufeff]*[=+\-@\uff1d\uff0b\uff0d\uff20]")

MEDIA_TYPES = {"csv": "text/csv; charset=utf-8", "json": "application/json"}


def for_spreadsheet(columns: Sequence[Column]) -> list[Column]:
    """The same columns, with text kept as text in CSV."""
    return [replace(column, spreadsheet_safe=True) for column in columns]


def csv_stream(rows: Iterable[dict], columns: Sequence[Column]) -> Iterator[str]:
    """Yield an RFC 4180 CSV, one chunk per header/row, with `\\r\\n` line endings.

    Uses `csv.writer` over an `io.StringIO` buffer truncated after each row —
    the `csv` module already implements RFC 4180 quoting; nothing here
    hand-rolls escaping.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")

    writer.writerow(
        [column.key if column.header is None else column.header for column in columns]
    )
    yield buffer.getvalue()
    buffer.seek(0)
    buffer.truncate(0)

    for row in rows:
        writer.writerow([_csv_cell(row.get(column.key), column) for column in columns])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)


def _csv_cell(value: object, column: Column) -> str:
    if column.spreadsheet_safe and isinstance(value, str) and _FORMULA_START.match(value):
        return "'" + value
    return _csv_value(value)


def _csv_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return _plain_float(value)
    return str(value)


def _plain_float(value: float) -> str:
    """Render a float in fixed notation, never scientific."""
    rendered = repr(value)
    if "e" in rendered or "E" in rendered:
        return format(Decimal(rendered), "f")
    return rendered


def json_stream(rows: Iterable[dict], columns: Sequence[Column]) -> Iterator[str]:
    """Yield a bare JSON array of row objects, element by element.

    Streamed as multiple chunks (`"["`, then one `json.dumps` per row with
    `","` separators, then `"]"`) rather than built up and yielded once, so
    a consumer sees time-to-first-byte instead of waiting for the whole
    payload to materialize as a string.
    """
    yield "["
    first = True
    for row in rows:
        record = {column.key: row.get(column.key) for column in columns}
        prefix = "" if first else ","
        first = False
        yield prefix + json.dumps(record)
    yield "]"


def filename(base: str, since: dt.date, until: dt.date, fmt: str) -> str:
    """Filename."""
    return f"{base}-{since.isoformat()}-{until.isoformat()}.{fmt}"
