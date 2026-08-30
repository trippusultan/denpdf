from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

from .config import settings


def ensure_store() -> Path:
    root = settings.store
    for sub in ("originals", "versions", "previews", "backups", "trash", "expired", "jobs"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def original_dir(doc_id: str) -> Path:
    path = ensure_store() / "originals" / doc_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def original_pdf(doc_id: str) -> Path:
    return original_dir(doc_id) / "original.pdf"


def version_path(doc_id: str, version_id: str) -> Path:
    folder = ensure_store() / "versions" / doc_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{version_id}.pdf"


def preview_path(key: str, page: int) -> Path:
    folder = ensure_store() / "previews" / key
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"page-{page}.png"


def lock_original(path: Path) -> None:
    os.chmod(path, 0o444)


def is_locked(path: Path) -> bool:
    if not path.exists():
        return False
    return (path.stat().st_mode & 0o222) == 0


def write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def copy_new(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    shutil.copyfile(src, tmp)
    tmp.replace(dest)


def trash_document(doc_id: str) -> Path:
    dest = ensure_store() / "trash" / doc_id
    dest.mkdir(parents=True, exist_ok=True)
    orig = ensure_store() / "originals" / doc_id
    vers = ensure_store() / "versions" / doc_id
    prev = ensure_store() / "previews" / doc_id
    if orig.exists():
        shutil.move(str(orig), str(dest / "originals"))
    if vers.exists():
        shutil.move(str(vers), str(dest / "versions"))
    if prev.exists():
        shutil.move(str(prev), str(dest / "previews"))
    return dest


def purge_trash(doc_id: str) -> None:
    dest = ensure_store() / "trash" / doc_id
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
