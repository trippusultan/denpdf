from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from .config import settings
from .errors import EngineFault, ToolUnavailable
from .names import is_office_name

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
TEXT_EXT = {".txt", ".md"}


def which_soffice() -> str | None:
    for candidate in (settings.libreoffice_bin, "soffice", "libreoffice"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def convert_to_pdf(src: Path, dest: Path) -> dict:
    ext = src.suffix.lower()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if ext == ".pdf":
        dest.write_bytes(src.read_bytes())
        return {"method": "copy", "warnings": []}
    if ext in IMAGE_EXT:
        _image_to_pdf(src, dest)
        return {"method": "image", "warnings": []}
    if ext in TEXT_EXT:
        _text_to_pdf(src, dest)
        return {"method": "text", "warnings": []}

    soffice = which_soffice()
    if is_office_name(src.name) and soffice:
        _libreoffice_convert(src, dest, soffice)
        return {"method": "libreoffice", "warnings": []}

    if ext in {".docx"}:
        _docx_to_pdf(src, dest)
        return {
            "method": "docx-fallback",
            "warnings": [
                "LibreOffice is not installed. denPDF extracted text from the Word file; layout, fonts, and images may differ."
            ],
        }
    if ext in {".pptx"}:
        _pptx_to_pdf(src, dest)
        return {
            "method": "pptx-fallback",
            "warnings": [
                "LibreOffice is not installed. denPDF extracted slide text only; design is not preserved."
            ],
        }
    if ext in {".xlsx"}:
        _xlsx_to_pdf(src, dest)
        return {
            "method": "xlsx-fallback",
            "warnings": [
                "LibreOffice is not installed. denPDF extracted cell values only."
            ],
        }

    if is_office_name(src.name):
        raise ToolUnavailable(
            "LibreOffice",
            "Install LibreOffice (soffice --headless) to convert Word, Excel, and PowerPoint with layout fidelity.",
        )
    raise EngineFault(f"Cannot convert '{ext}' files.", code="unsupported_type")


def _libreoffice_convert(src: Path, dest: Path, binary: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [
                binary,
                "--headless",
                "--norestore",
                "--convert-to",
                "pdf",
                "--outdir",
                tmp,
                str(src),
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        produced = list(Path(tmp).glob("*.pdf"))
        if result.returncode != 0 or not produced:
            raise EngineFault(
                "LibreOffice failed to convert this file.",
                status=502,
                code="convert_failed",
                details={"stderr": (result.stderr or "")[-800:]},
            )
        dest.write_bytes(produced[0].read_bytes())


def _image_to_pdf(src: Path, dest: Path) -> None:
    from PIL import Image

    image = Image.open(src)
    if image.mode in {"RGBA", "P"}:
        image = image.convert("RGB")
    else:
        image = image.convert("RGB")
    image.save(dest, "PDF", resolution=150.0)


def _text_to_pdf(src: Path, dest: Path) -> None:
    text = src.read_text(encoding="utf-8", errors="replace")
    _lines_to_pdf(text.splitlines() or [src.stem], dest, title=src.stem)


def _docx_to_pdf(src: Path, dest: Path) -> None:
    doc = Document(str(src))
    lines = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    _lines_to_pdf(lines or [src.stem], dest, title=src.stem)


def _pptx_to_pdf(src: Path, dest: Path) -> None:
    deck = Presentation(str(src))
    lines: list[str] = []
    for i, slide in enumerate(deck.slides, start=1):
        lines.append(f"— Slide {i} —")
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                lines.append(shape.text)
        lines.append("")
    _lines_to_pdf(lines or [src.stem], dest, title=src.stem)


def _xlsx_to_pdf(src: Path, dest: Path) -> None:
    wb = load_workbook(src, read_only=True, data_only=True)
    lines: list[str] = []
    for sheet in wb.worksheets:
        lines.append(f"— {sheet.title} —")
        for row in sheet.iter_rows(max_row=80, max_col=12, values_only=True):
            vals = ["" if v is None else str(v) for v in row]
            if any(vals):
                lines.append(" | ".join(vals))
        lines.append("")
    _lines_to_pdf(lines or [src.stem], dest, title=src.stem)


def _lines_to_pdf(lines: list[str], dest: Path, title: str) -> None:
    buf = io.BytesIO()
    width, height = letter
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle(title)
    y = height - 54
    c.setFont("Times-Bold", 14)
    c.drawString(54, y, title[:90])
    y -= 24
    c.setFont("Times-Roman", 10)
    for line in lines:
        for wrapped in _wrap(line, 96) or [""]:
            if y < 54:
                c.showPage()
                y = height - 54
                c.setFont("Times-Roman", 10)
            c.drawString(54, y, wrapped)
            y -= 13
    c.showPage()
    c.save()
    dest.write_bytes(buf.getvalue())


def _wrap(text: str, width: int) -> list[str]:
    text = text.replace("\t", "  ")
    if len(text) <= width:
        return [text]
    words = text.split(" ")
    rows: list[str] = []
    current = ""
    for word in words:
        trial = (current + " " + word).strip()
        if len(trial) > width and current:
            rows.append(current)
            current = word
        else:
            current = trial
    if current:
        rows.append(current)
    return rows


def tools_status() -> dict:
    return {
        "libreoffice": which_soffice() is not None,
        "tesseract": shutil.which(settings.tesseract_bin) is not None,
        "preview": True,
    }
