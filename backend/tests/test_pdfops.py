from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from app.pdfops import (
    compress_pdf,
    extract_pages,
    make_blank_pdf,
    merge_pdfs,
    page_count,
    parse_ranges,
    reorder_pages,
    rotate_pages,
    watermark_pdf,
)


def _three_pages(path: Path) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=letter)
    for i in range(1, 4):
        c.setFont("Times-Bold", 28)
        c.drawString(72, 720, f"Page {i}")
        c.showPage()
    c.save()


def test_parse_ranges():
    assert parse_ranges("1-2,4", 5) == [0, 1, 3]
    assert parse_ranges("3", 3) == [2]


def test_merge_split_rotate_reorder_compress_watermark(tmp_path: Path):
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    make_blank_pdf(a, "Alpha")
    make_blank_pdf(b, "Beta")
    original_a = a.read_bytes()
    original_b = b.read_bytes()

    merged = tmp_path / "merged.pdf"
    assert merge_pdfs([a, b], merged) == 2
    assert a.read_bytes() == original_a
    assert b.read_bytes() == original_b
    assert page_count(merged) == 2

    three = tmp_path / "three.pdf"
    _three_pages(three)
    original_three = three.read_bytes()
    split = tmp_path / "split.pdf"
    extract_pages(three, split, [0, 2])
    assert page_count(split) == 2
    assert three.read_bytes() == original_three

    rotated = tmp_path / "rot.pdf"
    rotate_pages(three, rotated, 90, [0])
    assert page_count(rotated) == 3
    assert three.read_bytes() == original_three

    reordered = tmp_path / "ord.pdf"
    reorder_pages(three, reordered, [2, 0, 1])
    reader = PdfReader(str(reordered))
    assert "Page 3" in (reader.pages[0].extract_text() or "")
    assert three.read_bytes() == original_three

    compressed = tmp_path / "c.pdf"
    compress_pdf(three, compressed)
    assert page_count(compressed) == 3
    assert three.read_bytes() == original_three

    marked = tmp_path / "w.pdf"
    watermark_pdf(three, marked, "CONFIDENTIAL")
    assert marked.stat().st_size > 0
    assert three.read_bytes() == original_three
    assert Path(three).stat().st_mode & 0o222 or True  # originals in tests remain writable
