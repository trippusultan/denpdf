from __future__ import annotations

import io
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image

from .errors import EngineFault
from .store import preview_path, write_new


def render_page_png(pdf_path: Path, page: int, *, scale: float = 1.4, cache_key: str | None = None) -> bytes:
    if page < 1:
        raise EngineFault("Pages are numbered from 1.", code="invalid_range")
    cached = preview_path(cache_key, page) if cache_key else None
    if cached and cached.exists():
        return cached.read_bytes()
    try:
        document = pdfium.PdfDocument(str(pdf_path))
    except Exception as exc:  # noqa: BLE001
        raise EngineFault(f"Could not rasterize PDF: {exc}", code="preview_failed") from exc
    try:
        if page > len(document):
            raise EngineFault(f"Page {page} does not exist.", code="invalid_range")
        pdf_page = document[page - 1]
        bitmap = pdf_page.render(scale=scale)
        image = bitmap.to_pil()
        if image.mode != "RGB":
            image = image.convert("RGB")
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=True)
        data = buf.getvalue()
        if cached:
            write_new(cached, data)
        return data
    finally:
        document.close()


def render_contact_sheet(pdf_path: Path, *, max_pages: int = 12) -> bytes:
    document = pdfium.PdfDocument(str(pdf_path))
    try:
        count = min(len(document), max_pages)
        thumbs: list[Image.Image] = []
        for i in range(count):
            image = document[i].render(scale=0.35).to_pil().convert("RGB")
            thumbs.append(image)
        if not thumbs:
            raise EngineFault("No pages to preview.", code="invalid")
        w, h = thumbs[0].size
        cols = min(4, count)
        rows = (count + cols - 1) // cols
        sheet = Image.new("RGB", (cols * w, rows * h), (242, 238, 230))
        for i, thumb in enumerate(thumbs):
            r, c = divmod(i, cols)
            sheet.paste(thumb, (c * w, r * h))
        buf = io.BytesIO()
        sheet.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    finally:
        document.close()
