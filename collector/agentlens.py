"""Offline personal usage report. Python 3.11+, standard library only."""

import argparse
import contextlib
import csv
import datetime as dt
import html
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path


def day(value):
    stamp = dt.datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("timestamp needs a timezone")
    return stamp.astimezone(dt.UTC).date()


def count(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,15}", value.strip()):
        value = int(value)
    if type(value) is not int or not 0 <= value <= 10**15:
        raise ValueError("expected a non-negative token count")
    return value


def label(value):
    return value if isinstance(value, str) and re.fullmatch(r"[\w.:/-]{1,100}", value) else "unknown"


@contextlib.contextmanager
def tolerate(skip):
    """Bad input stops the import, unless skip is given to count it and continue."""
    try:
        yield
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        if skip is None:
            raise
        skip()


def json_records(stream, skip=None):
    for index, line in enumerate(stream, 1):
        if not line.strip():
            continue
        with tolerate(skip):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise ValueError(f"invalid JSON on line {index}") from None
            if not isinstance(row, dict):
                raise ValueError(f"expected an object on line {index}")
            yield row


def claude(stream, skip=None):
    # Streaming transcripts can repeat a message for multiple content blocks.
    messages = {}
    for row in json_records(stream, skip):
        with tolerate(skip):
            if row.get("type") != "assistant":
                continue
            msg = row["message"]
            usage = msg.get("usage")
            if not usage:
                continue
            key = msg["id"]
            if not isinstance(key, str) or not key:
                raise ValueError("missing message identifier")
            messages[key] = (day(row["timestamp"]), label(msg.get("model")),
                             count(usage["input_tokens"]), count(usage["output_tokens"]))
    yield from messages.values()


def codex(stream, skip=None):
    previous = (0, 0)
    model = "unknown"
    for row in json_records(stream, skip):
        # The counters are cumulative and only advance after a readable record, so
        # the next one includes what an unreadable record would have added. After
        # a counter drops, records below the earlier total are skipped too, which
        # can leave out usage that followed a reset.
        with tolerate(skip):
            payload = row.get("payload") or {}
            if row.get("type") == "turn_context":
                model = label(payload.get("model"))
            if row.get("type") != "event_msg" or payload.get("type") != "token_count":
                continue
            usage = (payload.get("info") or {}).get("total_token_usage")
            if not usage:
                continue
            current = count(usage["input_tokens"]), count(usage["output_tokens"])
            if current == previous:
                continue
            if any(a < b for a, b in zip(current, previous)):
                raise ValueError("decreasing Codex counters, use one complete session per file")
            yield day(row["timestamp"]), model, current[0]-previous[0], current[1]-previous[1]
            previous = current


def cursor(stream, skip=None):
    reader = csv.DictReader(stream)
    fields = reader.fieldnames or []
    input_col = next((key for key in ("Input Tokens", "Input (w/o Cache Write)",
                                      "Input (w/o Cache)") if key in fields), None)
    if not input_col or not {"Date", "Model", "Output Tokens"}.issubset(fields):
        raise ValueError("unsupported usage export columns")
    for row in reader:
        with tolerate(skip):
            yield (day(row["Date"]), label(row["Model"]), count(row[input_col]),
                   count(row["Output Tokens"]))


def complete_lines(stream):
    for line in stream:
        # A live writer may be halfway through the last JSONL record.
        if not line.endswith(("\n", "\r")):
            try:
                json.loads(line)
            except (ValueError, RecursionError):
                return
        yield line


def collect(args, *, skipped=None):
    """Sum daily totals. Passing a Counter selects background mode, which skips
    unreadable input and counts it there by file name."""
    background = skipped is not None
    rows = {}
    seen = set()
    today = dt.datetime.now(dt.UTC).date()
    cutoff = today - dt.timedelta(days=args.days-1)
    period_start = dt.datetime.combine(cutoff, dt.time(), dt.UTC).timestamp()
    for provider, parser in (("Claude Code", claude), ("Codex", codex), ("Cursor", cursor)):
        for path in getattr(args, parser.__name__):
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"{provider} input must be a regular file")
            stat = path.stat()
            key = stat.st_dev, stat.st_ino
            if key in seen:
                continue
            seen.add(key)
            # A file last written before the period cannot hold records from it.
            if background and stat.st_mtime < period_start:
                continue
            found = False
            skip = (lambda name=str(path): skipped.update([name])) if background else None
            try:
                with path.open(encoding="utf-8-sig", errors="replace" if background else "strict",
                               newline="") as stream:
                    lines = complete_lines(stream) if background and parser != cursor else stream
                    for date, model, incoming, outgoing in parser(lines, skip):
                        found = True
                        if date < cutoff or date > today:
                            continue
                        group = (date.isoformat(), provider, model if args.models else "hidden")
                        totals = rows.setdefault(group, Counter())
                        totals.update(input_tokens=incoming, output_tokens=outgoing, records=1)
            except (OSError, ValueError, csv.Error):
                if not background:
                    raise
                skip()
            if not found and not background:
                raise ValueError(f"No supported usage records in a {provider} input")
    if not rows:
        raise ValueError("No usage in this window. Choose input files or expand --days.")
    return [dict(date=k[0], provider=k[1], model=k[2], **rows[k]) for k in sorted(rows, reverse=True)]


def render(rows):
    body = "".join(
        f"<tr><td>{row['date']}</td><td>{row['provider']}</td>"
        f"<td>{html.escape(row['model'])}</td><td>{row['input_tokens']:,}</td>"
        f"<td>{row['output_tokens']:,}</td></tr>" for row in rows
    )
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>AgentLens · Personal usage</title>
<style>
body{background:#0b0d12;color:#e6e9f0;font:14px system-ui;margin:5vw auto;max-width:970px;padding:16px}
h1{font-size:24px} b{color:#4cc3dd} p,th{color:#a6afc5}
div{overflow:auto;border:1px solid #222839;border-radius:10px}
table{background:#12151d;width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:12px;text-align:left;border-bottom:1px solid #222839;white-space:nowrap}
td:nth-last-child(-n+2),th:nth-last-child(-n+2){text-align:right}
</style><h1><b>AgentLens</b> · Personal usage</h1>
<p>Offline report · UTC days · Token definitions and cache accounting vary by provider.</p>
<div><table><thead><tr><th>Date</th><th>Provider</th><th>Model</th><th>Input tokens</th>
<th>Output tokens</th></tr></thead><tbody>""" + body + "</tbody></table></div></html>"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("claude", "codex", "cursor"):
        cli.add_argument("--"+name, type=Path, action="extend", nargs="+", default=[])
    cli.add_argument("--models", action="store_true", help="Include model labels")
    cli.add_argument("--days", type=int, default=30)
    cli.add_argument("--json", action="store_true", help="Emit daily metadata for the dashboard")
    cli.add_argument("--out", type=Path, help="New file only. Default is stdout.")
    args = cli.parse_args()
    if not 1 <= args.days <= 3650:
        cli.error("--days must be between 1 and 3650")
    try:
        rows = collect(args)
        result = json.dumps(dict(version=1, daily=rows), indent=2) if args.json else render(rows)
        if args.out:
            with os.fdopen(os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                           "w", encoding="utf-8") as output:
                output.write(result)
        else:
            print(result)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, csv.Error, OverflowError) as exc:
        # Never echo malformed input, file names or transcript contents.
        print(f"Cannot create report ({type(exc).__name__}). Check format, dates and output path.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
