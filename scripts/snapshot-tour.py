"""Generate the public tour snapshot without connecting to a deployed environment."""

import json
import subprocess
import uuid
from pathlib import Path

root = Path(__file__).resolve().parents[1]
name = "tour-" + uuid.uuid4().hex[:12]


def docker(*args, **kwargs):
    return subprocess.check_output(
        ["docker", *args], timeout=120, text=True, **kwargs
    ).strip()


docker("network", "create", "--internal", name)
try:
    db = docker(
        "run",
        "-d",
        "--network",
        name,
        "--network-alias",
        "db",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "--health-cmd",
        "pg_isready -h 127.0.0.1 -U postgres",
        "--health-interval",
        "1s",
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "postgres:16-alpine",
    )
    try:
        import time

        for _ in range(30):
            if docker("inspect", "-f", "{{.State.Health.Status}}", db) == "healthy":
                break
            time.sleep(1)
        else:
            raise TimeoutError("Temporary database did not start")
        result = docker(
            "run",
            "--rm",
            "-i",
            "--name",
            name,
            "--network",
            name,
            "-e",
            "AGENTLENS_DEMO=true",
            "-e",
            "PUBLIC_BASE_URL=http://localhost",
            "-e",
            "DATABASE_URL=postgresql+psycopg://postgres@db/postgres",
            "ghcr.io/the-peretz/agentlens:v0.2.0",
            "sh",
            "-ec",
            "alembic upgrade head >&2 && python -m app.demo >&2 && python -",
            input=(root / "scripts/export-tour.py").read_text(),
        )
        data = json.loads(result)
        assert data["30"]["skills"]["skills"]
        (root / "frontend/tour/sample.json").write_text(result + "\n")
    finally:
        subprocess.run(
            ["docker", "rm", "-f", name], capture_output=True, timeout=20, check=False
        )
        docker("rm", "-f", "-v", db)
finally:
    docker("network", "rm", name)
