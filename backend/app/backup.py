from __future__ import annotations

import hashlib
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .config import settings
from .db import execute, fetchall
from .store import ensure_store, sha256_file


def create_backup() -> dict:
    root = ensure_store()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_id = f"bak_{stamp}"
    dest = root / "backups" / f"{backup_id}.zip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if "backups" in path.parts and path.suffix == ".zip":
                continue
            zf.write(path, path.relative_to(root).as_posix())
    digest = sha256_file(dest)
    execute(
        """
        insert into backups (id, rel_path, byte_size, sha256)
        values (%s, %s, %s, %s)
        """,
        (backup_id, f"backups/{backup_id}.zip", dest.stat().st_size, digest),
    )
    return {
        "id": backup_id,
        "path": str(dest),
        "byte_size": dest.stat().st_size,
        "sha256": digest,
    }


def list_backups() -> list[dict]:
    return fetchall("select * from backups order by created_at desc")


def backup_file(backup_id: str) -> Path:
    row = fetchall("select * from backups where id = %s", (backup_id,))
    if not row:
        raise FileNotFoundError(backup_id)
    return settings.store / row[0]["rel_path"]


def export_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
