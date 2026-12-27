"""Exercise the installed CLI in an isolated home with synthetic records."""

import datetime as dt
import json
import os
import subprocess
import tempfile
from pathlib import Path


def check(home):
    def invoke(*args, success=True):
        result = subprocess.run(
            args,
            cwd=home,
            env=dict(os.environ, HOME=str(home)),
            capture_output=True,
            check=False,
            text=True,
            timeout=15,
        )
        assert (result.returncode == 0) == success, result.stderr
        return result.stdout

    stamp = dt.datetime.now(dt.UTC).isoformat()
    usage = {"input_tokens": 11, "output_tokens": 4}
    claude = {
        "timestamp": stamp,
        "type": "assistant",
        "message": {"id": "private-id", "model": "private-model", "usage": usage},
    }
    codex = {
        "timestamp": stamp,
        "type": "event_msg",
        "payload": {"type": "token_count", "info": {"total_token_usage": usage}},
    }
    for filename, record in [("session.jsonl", claude), ("rollout-test.jsonl", codex)]:
        (home / filename).write_text((json.dumps(record) + "\n") * 2)
    (home / "sample.csv").write_text(
        f"Date,Model,Input Tokens,Output Tokens\n{stamp},private-model,11,4\n"
    )
    sources = [
        "--cursor",
        "sample.csv",
        "--claude",
        "session.jsonl",
        "--codex",
        "rollout-test.jsonl",
    ]
    output = invoke("agentlens-collector", "--json", *sources)
    assert "private-" not in output
    report = json.loads(output)
    rows = report["daily"]
    assert {r["provider"] for r in rows} == {"Claude Code", "Codex", "Cursor"}
    assert len(rows) == 3
    assert all(
        (r["input_tokens"], r["output_tokens"], r["records"]) == (11, 4, 1)
        for r in rows
    )
    invoke("agentlens-collector", "--out", "summary.html", *sources)
    invoke("agentlens-collector", "--out", "summary.html", *sources, success=False)
    directory = home / ".config" / "agentlens"
    assert not directory.exists()
    invoke("agentlens-background", "configure", *sources)
    invoke("agentlens-background", "run")
    assert json.loads((directory / "report.json").read_text()) == report
    assert (directory / "report.html").read_bytes() == (
        home / "summary.html"
    ).read_bytes()
    for filename in ["collector.json", "report.json", "report.html"]:
        assert (directory / filename).stat().st_mode & 0o077 == 0


with tempfile.TemporaryDirectory() as tmp:
    check(Path(tmp).resolve())
print("Installed collector and background commands passed")
