from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture(scope="session")
def pg_server(tmp_path_factory):
    port = _free_port()
    data_dir = tmp_path_factory.mktemp("pg")
    cmd = [
        "node",
        str(ROOT / "node_modules" / "@electric-sql" / "pglite-socket" / "dist" / "scripts" / "server.js"),
        "--db",
        str(data_dir),
        "--port",
        str(port),
        "--host",
        "127.0.0.1",
        "--max-connections",
        "8",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    url = f"postgresql://postgres:postgres@127.0.0.1:{port}/postgres"
    deadline = time.time() + 20
    last = None
    while time.time() < deadline:
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=0.3)
            sock.close()
            break
        except OSError as exc:
            last = exc
            if proc.poll() is not None:
                out = proc.stdout.read().decode() if proc.stdout else ""
                raise RuntimeError(f"pglite-server exited: {out}") from last
            time.sleep(0.2)
    else:
        proc.kill()
        raise RuntimeError(f"pglite-server did not start: {last}")
    os.environ["DENPDF_DATABASE_URL"] = url
    yield {"url": url, "port": port}
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


@pytest.fixture()
def client(pg_server, tmp_path, monkeypatch):
    monkeypatch.setenv("DENPDF_DATABASE_URL", pg_server["url"])
    monkeypatch.setenv("DENPDF_STORE", str(tmp_path / "store"))
    sys.path.insert(0, str(BACKEND))
    from app.config import settings

    settings.denpdf_database_url = pg_server["url"]
    settings.denpdf_store = tmp_path / "store"
    from app import db as dbmod

    if dbmod._conn is not None:
        try:
            dbmod._conn.close()
        except Exception:
            pass
        dbmod._conn = None
    from app.db import init_db
    from app.store import ensure_store

    ensure_store()
    init_db()
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
