from __future__ import annotations

import re
from pathlib import Path

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_ALLOWED_EXT = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".odt",
    ".ods",
    ".odp",
    ".txt",
    ".md",
    ".rtf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".webp",
}


def safe_filename(name: str, fallback: str = "document.pdf") -> str:
    raw = Path(name or "").name.strip() or fallback
    raw = raw.replace("\x00", "")
    while ".." in raw:
        raw = raw.replace("..", ".")
    stem = _UNSAFE.sub("-", Path(raw).stem)[:80].strip(".-_") or "document"
    ext = Path(raw).suffix.lower()
    if ext not in _ALLOWED_EXT:
        ext = ".pdf"
    return f"{stem}{ext}"


def is_pdf_name(name: str) -> bool:
    return Path(name).suffix.lower() == ".pdf"


def is_office_name(name: str) -> bool:
    return Path(name).suffix.lower() in {
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
        ".rtf",
    }
