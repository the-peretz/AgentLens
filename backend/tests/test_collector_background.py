"""Background collection keeps going past input it cannot read."""

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NOW = dt.datetime.now(dt.UTC)


def run(home, script, *args, check=True):
    result = subprocess.run(
        [sys.executable, str(ROOT / "collector" / script), *args],
        cwd=home,
        env=dict(os.environ, HOME=str(home)),
        capture_output=True,
        text=True,
        timeout=20,
    )
    if check:
        assert result.returncode == 0, result.stderr
    return result


def message(key, tokens=10, stamp=NOW):
    usage = {"input_tokens": tokens, "output_tokens": 1}
    return json.dumps(
        {
            "timestamp": stamp.isoformat(),
            "type": "assistant",
            "message": {"id": key, "model": "model", "usage": usage},
        }
    )


def token_count(tokens, stamp=None):
    usage = {"input_tokens": tokens, "output_tokens": tokens}
    return json.dumps(
        {
            "timestamp": stamp or NOW.isoformat(),
            "type": "event_msg",
            "payload": {"type": "token_count", "info": {"total_token_usage": usage}},
        }
    )


@pytest.fixture
def home(tmp_path):
    (tmp_path / "claude").mkdir()
    (tmp_path / "codex").mkdir()
    return tmp_path.resolve()


def configure(home, *sources):
    run(home, "background.py", "configure", *sources)


def totals(home):
    report = json.loads((home / ".config/agentlens/report.json").read_text())
    return {
        row["provider"]: (row["input_tokens"], row["output_tokens"], row["records"])
        for row in report["daily"]
    }


def test_resumed_session_with_a_cut_line(home):
    session = home / "claude/private-project.jsonl"
    session.write_text(message("a") + "\n")
    (home / "claude/other.jsonl").write_text(message("b") + "\n")
    configure(home, "--claude", "claude")
    listing = home / ".config/agentlens/skipped.txt"
    assert run(home, "background.py", "run").stderr == ""
    assert totals(home)["Claude Code"] == (20, 2, 2)
    assert not listing.exists()

    # A crash cut a record off, then the resumed session appended to the same line.
    with session.open("a") as out:
        out.write(message("cut")[:40] + message("merged") + "\n" + message("c") + "\n")
    result = run(home, "background.py", "run")
    assert totals(home)["Claude Code"] == (30, 3, 3)
    assert "Skipped 1 " in result.stderr
    assert "private-project" not in result.stdout + result.stderr
    assert listing.read_text() == f"1\t{session}\n"
    assert listing.stat().st_mode & 0o077 == 0

    session.write_text(message("a") + "\n")
    run(home, "background.py", "run")
    assert not listing.exists()


def test_bad_records_bytes_and_files_do_not_stop_the_run(home):
    bad = [
        b"\xff\xfe not text",
        b"[1]",
        b'{"type":"assistant"}',
        b"[" * 100_000,
        message("x", stamp=NOW.replace(tzinfo=None)).encode(),
    ]
    session = home / "claude/session.jsonl"
    session.write_bytes(b"\n".join([*bad, message("a").encode()]) + b"\n")
    export = home / "cursor.csv"
    export.write_text(
        "Date,Model,Input Tokens,Output Tokens\n"
        f"{NOW.isoformat()},m,5,6\n{NOW.isoformat()},m,cut\n"
    )
    unknown = home / "unknown.csv"
    unknown.write_text("Wrong,Columns\n1,2\n")
    configure(home, "--claude", "claude", "--cursor", "cursor.csv", "unknown.csv")
    result = run(home, "background.py", "run")
    assert totals(home) == {"Claude Code": (10, 1, 1), "Cursor": (5, 6, 1)}
    assert "Skipped 7 " in result.stderr
    listing = (home / ".config/agentlens/skipped.txt").read_text().splitlines()
    assert sorted(listing) == sorted([f"5\t{session}", f"1\t{export}", f"1\t{unknown}"])


def test_skipped_codex_counters_are_counted_once(home):
    (home / "codex/rollout-a.jsonl").write_text(
        "\n".join(
            [
                token_count(10),
                token_count(25)[:30],
                token_count(30, stamp="not a time"),
                token_count(5),  # lower than before
                token_count(40),
            ]
        )
        + "\n"
    )
    configure(home, "--codex", "codex")
    run(home, "background.py", "run")
    assert totals(home)["Codex"] == (40, 40, 2)


def test_files_older_than_the_period_are_not_read(home):
    old = home / "claude/old.jsonl"
    old.write_text("broken\n" + message("old") + "\n")
    then = (NOW - dt.timedelta(days=100)).timestamp()
    os.utime(old, (then, then))
    (home / "claude/new.jsonl").write_text(message("new") + "\n")
    configure(home, "--claude", "claude")
    assert run(home, "background.py", "run").stderr == ""
    assert totals(home)["Claude Code"] == (10, 1, 1)


def test_nothing_readable_keeps_the_last_report(home):
    session = home / "claude/session.jsonl"
    session.write_text(message("a") + "\n")
    configure(home, "--claude", "claude")
    run(home, "background.py", "run")
    session.write_text("broken\n")
    result = run(home, "background.py", "run", check=False)
    assert result.returncode == 1 and "Skipped 1 " in result.stderr
    assert totals(home)["Claude Code"] == (10, 1, 1)
    assert (home / ".config/agentlens/skipped.txt").read_text() == f"1\t{session}\n"


def test_missing_sources_are_skipped(home):
    (home / "claude/session.jsonl").write_text(message("a") + "\n")
    export = home / "cursor.csv"
    export.write_text(f"Date,Model,Input Tokens,Output Tokens\n{NOW.isoformat()},m,5,6\n")
    configure(home, "--claude", "claude", "--codex", "codex", "--cursor", "cursor.csv")
    (home / "codex").rmdir()
    export.unlink()
    result = run(home, "background.py", "run")
    assert totals(home) == {"Claude Code": (10, 1, 1)}
    assert "Skipped 2 records or files." in result.stderr
    listing = (home / ".config/agentlens/skipped.txt").read_text().splitlines()
    assert sorted(listing) == sorted([f"1\t{home / 'codex'}", f"1\t{export}"])

    (home / "claude/session.jsonl").unlink()
    (home / "claude").rmdir()
    result = run(home, "background.py", "run", check=False)
    assert result.returncode == 1 and "Skipped 3 " in result.stderr
    assert totals(home) == {"Claude Code": (10, 1, 1)}


@pytest.mark.parametrize("target", ["elsewhere", "nowhere"])
def test_source_replaced_by_a_link_is_refused(home, target):
    (home / "claude/session.jsonl").write_text(message("a") + "\n")
    configure(home, "--claude", "claude", "--codex", "codex")
    (home / "elsewhere").mkdir()
    (home / "codex").rmdir()
    (home / "codex").symlink_to(home / target)
    result = run(home, "background.py", "run", check=False)
    assert result.returncode == 1 and "Collector failed (ValueError)" in result.stderr
    assert not (home / ".config/agentlens/report.json").exists()


def test_one_off_report_stays_strict(home):
    session = home / "claude/session.jsonl"
    session.write_text("broken\n" + message("a") + "\n")
    result = run(home, "agentlens.py", "--claude", str(session), check=False)
    assert result.returncode == 1 and "Cannot create report (ValueError)" in result.stderr
