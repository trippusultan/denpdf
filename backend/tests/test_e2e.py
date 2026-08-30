from __future__ import annotations

from io import BytesIO

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def _pdf(title: str) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setFont("Times-Bold", 22)
    c.drawString(72, 720, title)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_upload_merge_version_event_original_immutable(client):
    first = _pdf("One")
    second = _pdf("Two")
    a = client.post("/documents", files={"file": ("one.pdf", first, "application/pdf")})
    b = client.post("/documents", files={"file": ("two.pdf", second, "application/pdf")})
    assert a.status_code == 200, a.text
    assert b.status_code == 200, b.text
    doc_a = a.json()["document"]
    doc_b = b.json()["document"]
    assert doc_a["original_immutable"] is True
    assert doc_a["sha256"]

    merged = client.post("/merge", json={"document_ids": [doc_a["id"], doc_b["id"]]})
    assert merged.status_code == 200, merged.text
    result = merged.json()["document"]
    assert result["page_count"] == 2
    assert result["kind"] == "merged"

    rotated = client.post(f"/documents/{doc_a['id']}/rotate", json={"degrees": 90})
    assert rotated.status_code == 200, rotated.text
    body = rotated.json()["document"]
    assert body["versions"]
    assert body["versions"][0]["operation"] == "rotate"

    original = client.get(f"/documents/{doc_a['id']}/download?original=true")
    assert original.status_code == 200
    assert original.content == first

    log = client.get("/events")
    assert log.status_code == 200
    actions = {row["action"] for row in log.json()["events"]}
    assert "ingest" in actions
    assert "merge" in actions
    assert "rotate" in actions
    assert "download" in actions

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["postgres"] is True
    assert "low_stakes_warning" in ready.json()
