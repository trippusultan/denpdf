from __future__ import annotations

import io
import re
from pathlib import Path

import pikepdf
from pikepdf import Name, ObjectStreamMode, Pdf, Rectangle
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from .errors import EngineFault

RANGE_TOKEN = re.compile(r"^\s*(\d+)(?:\s*-\s*(\d+))?\s*$")


def open_pdf(path: Path, password: str | None = None) -> Pdf:
    try:
        return Pdf.open(path, password=password or "")
    except pikepdf.PasswordError as exc:
        raise EngineFault(
            "This PDF is encrypted. Provide the owner password to continue.",
            status=409,
            code="encrypted",
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise EngineFault(f"Could not open PDF: {exc}", status=400, code="invalid_pdf") from exc


def page_count(path: Path, password: str | None = None) -> int:
    with open_pdf(path, password) as pdf:
        return len(pdf.pages)


def parse_ranges(spec: str, total: int) -> list[int]:
    """Parse '1-3,5,8-9' into 0-based unique ordered page indexes."""
    if not spec or not spec.strip():
        raise EngineFault("Page range is required.", code="invalid_range")
    indexes: list[int] = []
    seen: set[int] = set()
    for raw in spec.split(","):
        match = RANGE_TOKEN.match(raw)
        if not match:
            raise EngineFault(f"Invalid page range '{raw.strip()}'.", code="invalid_range")
        start = int(match.group(1))
        end = int(match.group(2) or match.group(1))
        if start < 1 or end < 1 or start > total or end > total or end < start:
            raise EngineFault(
                f"Page range {start}-{end} is outside 1–{total}.",
                code="invalid_range",
            )
        for page in range(start, end + 1):
            idx = page - 1
            if idx not in seen:
                seen.add(idx)
                indexes.append(idx)
    if not indexes:
        raise EngineFault("No pages selected.", code="invalid_range")
    return indexes


def merge_pdfs(paths: list[Path], dest: Path, password: str | None = None) -> int:
    if len(paths) < 2:
        raise EngineFault("Merge needs at least two PDFs.", code="invalid")
    opened: list[Pdf] = []
    try:
        out = Pdf.new()
        for path in paths:
            src = open_pdf(path, password)
            opened.append(src)
            out.pages.extend(src.pages)
        _save(out, dest)
        return len(out.pages)
    finally:
        for pdf in opened:
            pdf.close()


def extract_pages(src: Path, dest: Path, indexes: list[int], password: str | None = None) -> int:
    with open_pdf(src, password) as pdf:
        out = Pdf.new()
        for idx in indexes:
            if idx < 0 or idx >= len(pdf.pages):
                raise EngineFault(f"Page {idx + 1} does not exist.", code="invalid_range")
            out.pages.append(pdf.pages[idx])
        _save(out, dest)
        return len(out.pages)


def reorder_pages(src: Path, dest: Path, order: list[int], password: str | None = None) -> int:
    with open_pdf(src, password) as pdf:
        total = len(pdf.pages)
        if sorted(order) != list(range(total)):
            raise EngineFault(
                "Reorder must list every page index exactly once (0-based).",
                code="invalid_order",
            )
        out = Pdf.new()
        for idx in order:
            out.pages.append(pdf.pages[idx])
        _save(out, dest)
        return len(out.pages)


def rotate_pages(
    src: Path,
    dest: Path,
    degrees: int,
    indexes: list[int] | None = None,
    password: str | None = None,
) -> int:
    if degrees % 90 != 0:
        raise EngineFault("Rotation must be a multiple of 90 degrees.", code="invalid")
    with open_pdf(src, password) as pdf:
        targets = indexes if indexes is not None else list(range(len(pdf.pages)))
        for idx in targets:
            if idx < 0 or idx >= len(pdf.pages):
                raise EngineFault(f"Page {idx + 1} does not exist.", code="invalid_range")
            pdf.pages[idx].rotate(degrees, relative=True)
        _save(pdf, dest)
        return len(pdf.pages)


def compress_pdf(src: Path, dest: Path, password: str | None = None) -> int:
    with open_pdf(src, password) as pdf:
        try:
            pdf.remove_unreferenced_resources()
        except Exception:
            pass
        _save(pdf, dest, aggressive=True)
        return len(pdf.pages)


def watermark_pdf(
    src: Path,
    dest: Path,
    text: str,
    *,
    opacity: float = 0.18,
    position: str = "diagonal",
    password: str | None = None,
) -> int:
    text = (text or "").strip()
    if not text:
        raise EngineFault("Watermark text is required.", code="invalid")
    opacity = min(max(opacity, 0.05), 0.6)
    with open_pdf(src, password) as pdf:
        for page in pdf.pages:
            box = page.trimbox if "/TrimBox" in page else page.mediabox
            width = float(box[2] - box[0])
            height = float(box[3] - box[1])
            overlay = _watermark_page(width, height, text, opacity, position)
            with Pdf.open(overlay) as mark:
                page.add_overlay(mark.pages[0], rect=Rectangle(0, 0, width, height))
        _save(pdf, dest)
        return len(pdf.pages)


def redact_pdf(
    src: Path,
    dest: Path,
    rects: list[dict],
    password: str | None = None,
) -> int:
    if not rects:
        raise EngineFault("Provide at least one redaction rectangle.", code="invalid")
    with open_pdf(src, password) as pdf:
        grouped: dict[int, list[dict]] = {}
        for rect in rects:
            page = int(rect["page"])
            grouped.setdefault(page, []).append(rect)
        for page_no, items in grouped.items():
            if page_no < 0 or page_no >= len(pdf.pages):
                raise EngineFault(f"Page {page_no + 1} does not exist.", code="invalid_range")
            page = pdf.pages[page_no]
            box = page.mediabox
            width = float(box[2] - box[0])
            height = float(box[3] - box[1])
            overlay = _redact_overlay(width, height, items)
            with Pdf.open(overlay) as cover:
                page.add_overlay(cover.pages[0], rect=Rectangle(0, 0, width, height))
        _save(pdf, dest)
        return len(pdf.pages)


def annotate_pdf(
    src: Path,
    dest: Path,
    notes: list[dict],
    password: str | None = None,
) -> int:
    if not notes:
        raise EngineFault("Provide at least one annotation.", code="invalid")
    with open_pdf(src, password) as pdf:
        for note in notes:
            page_no = int(note["page"])
            if page_no < 0 or page_no >= len(pdf.pages):
                raise EngineFault(f"Page {page_no + 1} does not exist.", code="invalid_range")
            page = pdf.pages[page_no]
            box = page.mediabox
            width = float(box[2] - box[0])
            height = float(box[3] - box[1])
            overlay = _note_overlay(width, height, note)
            with Pdf.open(overlay) as mark:
                page.add_overlay(mark.pages[0], rect=Rectangle(0, 0, width, height))
        _save(pdf, dest)
        return len(pdf.pages)


def stamp_signature_fields(
    src: Path,
    dest: Path,
    fields: list[dict],
    password: str | None = None,
) -> int:
    with open_pdf(src, password) as pdf:
        for field in fields:
            page_no = int(field["page"])
            if page_no < 0 or page_no >= len(pdf.pages):
                continue
            page = pdf.pages[page_no]
            box = page.mediabox
            width = float(box[2] - box[0])
            height = float(box[3] - box[1])
            overlay = _signature_overlay(width, height, field)
            with Pdf.open(overlay) as mark:
                page.add_overlay(mark.pages[0], rect=Rectangle(0, 0, width, height))
        _save(pdf, dest)
        return len(pdf.pages)


def write_seal_metadata(src: Path, dest: Path, digest: str, password: str | None = None) -> None:
    with open_pdf(src, password) as pdf:
        with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
            meta["xmp:CreatorTool"] = "denPDF"
            meta["pdf:Keywords"] = f"denpdf-seal:{digest}"
        pdf.docinfo[Name("/denPDFSeal")] = digest
        pdf.docinfo[Name("/Producer")] = "denPDF local bindery"
        _save(pdf, dest)


def _save(pdf: Pdf, dest: Path, aggressive: bool = False) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    kwargs = dict(
        compress_streams=True,
        object_stream_mode=ObjectStreamMode.generate,
        deterministic_id=True,
    )
    if aggressive:
        kwargs["recompress_flate"] = True
    pdf.save(tmp, **kwargs)
    tmp.replace(dest)


def _watermark_page(width: float, height: float, text: str, opacity: float, position: str) -> io.BytesIO:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.saveState()
    c.setFillColorRGB(0.12, 0.10, 0.08, alpha=opacity)
    c.setFont("Times-Bold", max(18, min(width, height) / 10))
    if position == "footer":
        c.drawCentredString(width / 2, 18, text)
    else:
        c.translate(width / 2, height / 2)
        c.rotate(32)
        c.drawCentredString(0, 0, text)
    c.restoreState()
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


def _redact_overlay(width: float, height: float, items: list[dict]) -> io.BytesIO:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.setFillColorRGB(0.08, 0.07, 0.06)
    for item in items:
        x = float(item["x"]) * width
        y = float(item["y"]) * height
        w = float(item["w"]) * width
        h = float(item["h"]) * height
        c.rect(x, y, w, h, fill=1, stroke=0)
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


def _note_overlay(width: float, height: float, note: dict) -> io.BytesIO:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    x = float(note.get("x", 0.1)) * width
    y = float(note.get("y", 0.8)) * height
    text = str(note.get("text") or "Note")[:240]
    kind = str(note.get("kind") or "note")
    if kind == "highlight":
        c.setFillColorRGB(0.95, 0.82, 0.32, alpha=0.35)
        w = float(note.get("w", 0.4)) * width
        h = float(note.get("h", 0.04)) * height
        c.rect(x, y, w, h, fill=1, stroke=0)
    else:
        c.setFillColorRGB(0.98, 0.93, 0.72)
        c.setStrokeColorRGB(0.42, 0.32, 0.16)
        c.roundRect(x, y, min(220, width * 0.45), 36, 4, fill=1, stroke=1)
        c.setFillColorRGB(0.12, 0.10, 0.08)
        c.setFont("Times-Roman", 9)
        c.drawString(x + 8, y + 14, text[:42])
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


def _signature_overlay(width: float, height: float, field: dict) -> io.BytesIO:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    x = float(field["x"]) * width
    y = float(field["y"]) * height
    w = float(field["w"]) * width
    h = float(field["h"]) * height
    name = str(field.get("signed_name") or "")
    label = str(field.get("label") or "Signature")
    c.setStrokeColorRGB(0.21, 0.33, 0.42)
    c.setFillColorRGB(0.97, 0.96, 0.93, alpha=0.92)
    c.roundRect(x, y, w, h, 3, fill=1, stroke=1)
    c.setFillColorRGB(0.21, 0.33, 0.42)
    c.setFont("Times-Italic", max(9, min(h * 0.45, 16)))
    c.drawString(x + 8, y + h / 2 - 4, name or label)
    if field.get("consented_at"):
        c.setFont("Times-Roman", 7)
        c.drawString(x + 8, y + 6, f"Local acknowledgement · {field['consented_at'][:19]}")
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


def make_blank_pdf(dest: Path, title: str = "Untitled") -> int:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter
    c.setFillColorRGB(0.12, 0.10, 0.08)
    c.setFont("Times-Bold", 18)
    c.drawString(72, height - 72, title)
    c.setFont("Times-Roman", 11)
    c.setFillColorRGB(0.38, 0.34, 0.30)
    c.drawString(72, height - 96, "Created locally with denPDF. This page is a blank original.")
    c.showPage()
    c.save()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(buf.getvalue())
    return 1


# Keep pypdf import live for tests that compare readers
def count_with_pypdf(path: Path) -> int:
    reader = PdfReader(str(path))
    return len(reader.pages)


def writer_from_pages(src: Path, indexes: list[int], dest: Path) -> None:
    reader = PdfReader(str(src))
    writer = PdfWriter()
    for idx in indexes:
        writer.add_page(reader.pages[idx])
    with dest.open("wb") as handle:
        writer.write(handle)
