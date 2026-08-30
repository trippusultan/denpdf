from __future__ import annotations

import io
import shutil
from pathlib import Path

import pikepdf
import pypdfium2 as pdfium
from pypdf import PdfReader
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from .config import settings
from .errors import EngineFault, ToolUnavailable
from .pdfops import _save, open_pdf


def ocr_pdf(src: Path, dest: Path) -> dict:
    existing = _extract_text(src)
    tesseract = shutil.which(settings.tesseract_bin)
    if tesseract:
        return _tesseract_ocr(src, dest, tesseract)
    if existing.strip():
        _text_layer_pdf(src, dest, existing)
        return {
            "method": "text-extract",
            "warnings": [
                "Tesseract is not installed. denPDF copied the existing text layer into a new version; scanned pages were not recognized."
            ],
            "text": existing[:8000],
        }
    raise ToolUnavailable(
        "Tesseract",
        "Install tesseract-ocr to recognize scanned pages. denPDF will then write a searchable PDF version.",
    )


def _extract_text(src: Path) -> str:
    try:
        reader = PdfReader(str(src))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return ""


def _tesseract_ocr(src: Path, dest: Path, binary: str) -> dict:
    import subprocess
    import tempfile

    import pytesseract
    from PIL import Image

    pytesseract.pytesseract.tesseract_cmd = binary
    document = pdfium.PdfDocument(str(src))
    texts: list[str] = []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            images: list[Path] = []
            for i in range(len(document)):
                image = document[i].render(scale=2).to_pil().convert("RGB")
                path = Path(tmp) / f"page-{i + 1}.png"
                image.save(path)
                images.append(path)
                texts.append(pytesseract.image_to_string(Image.open(path)))
            combined = "\n\n".join(texts)
            _text_layer_pdf(src, dest, combined)
            return {"method": "tesseract", "warnings": [], "text": combined[:8000]}
    except Exception as exc:  # noqa: BLE001
        raise EngineFault(f"OCR failed: {exc}", status=502, code="ocr_failed") from exc
    finally:
        document.close()


def _text_layer_pdf(src: Path, dest: Path, text: str) -> None:
    """Keep original pages and append a plain-text transcript page."""
    with open_pdf(src) as pdf:
        transcript = _transcript_pdf(text)
        with pikepdf.Pdf.open(transcript) as extra:
            pdf.pages.extend(extra.pages)
        _save(pdf, dest)


def _transcript_pdf(text: str) -> io.BytesIO:
    buf = io.BytesIO()
    width, height = letter
    c = canvas.Canvas(buf, pagesize=letter)
    c.setFont("Times-Bold", 13)
    c.drawString(54, height - 54, "denPDF text transcript")
    c.setFont("Times-Roman", 9)
    y = height - 76
    for raw in (text or "(no text)").splitlines() or ["(no text)"]:
        line = raw[:110]
        if y < 54:
            c.showPage()
            y = height - 54
            c.setFont("Times-Roman", 9)
        c.drawString(54, y, line)
        y -= 11
    c.showPage()
    c.save()
    buf.seek(0)
    return buf
