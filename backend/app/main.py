from __future__ import annotations

from pathlib import Path
from typing import Any

from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from . import events
from . import inspect as inspect_mod
from . import ocr as ocr_mod
from . import pdfops
from . import preview as preview_mod
from . import service
from .backup import backup_file, list_backups
from .db import init_db
from .errors import EngineFault
from .store import ensure_store, original_pdf, sha256_file

@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_store()
    init_db()
    yield


app = FastAPI(
    title="denPDF engine",
    version="1.0.0",
    description="Local PDF bindery. Originals stay immutable. No vendor upload.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(EngineFault)
async def engine_fault(_request: Request, exc: EngineFault) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={"ok": False, "code": exc.code, "message": exc.message, "details": exc.details},
    )


@app.exception_handler(Exception)
async def unexpected(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "code": "engine_error",
            "message": "The local engine hit a recoverable error.",
            "details": {"error": str(exc)},
        },
    )


@app.get("/health")
def health() -> dict:
    return {"ok": True, "name": "denPDF", "version": "1.0.0"}


@app.get("/ready")
def ready() -> dict:
    try:
        info = service.tools()
        info["ok"] = True
        return info
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "code": "unavailable",
                "message": "The local engine is not ready.",
                "details": {"error": str(exc)},
            },
        )


@app.get("/documents")
def list_documents(include_deleted: bool = False) -> dict:
    return {"ok": True, "documents": service.list_documents(include_deleted=include_deleted)}


@app.post("/documents")
async def upload_document(
    file: UploadFile = File(...),
    expiry_days: int | None = Form(default=None),
) -> dict:
    data = await file.read()
    doc = service.create_from_upload(file.filename or "document.pdf", data, expiry_days=expiry_days)
    return {"ok": True, "document": doc}


@app.post("/documents/blank")
def blank_document(title: str = "Untitled") -> dict:
    return {"ok": True, "document": service.create_blank(title)}


@app.get("/documents/{doc_id}")
def get_document(doc_id: str) -> dict:
    doc = service.get_document(doc_id)
    if not doc:
        raise EngineFault("Document not found.", status=404, code="not_found")
    path = service.resolve_pdf(doc_id)
    doc["inspect"] = inspect_mod.inspect_pdf(path)
    doc["sign"] = service.list_sign_state(doc_id)
    return {"ok": True, "document": doc}


@app.get("/documents/{doc_id}/download")
def download_document(doc_id: str, version_id: str | None = None, original: bool = False) -> FileResponse:
    path = original_pdf(doc_id) if original else service.resolve_pdf(doc_id, version_id)
    if not path.exists():
        raise EngineFault("File is missing.", status=404, code="not_found")
    doc = service.get_document(doc_id)
    name = (doc or {}).get("safe_name") or "document.pdf"
    if version_id:
        versions = (doc or {}).get("versions") or []
        match = next((v for v in versions if v["id"] == version_id), None)
        if match:
            name = match["output_name"]
    events.record(
        "download",
        document_id=doc_id,
        version_id=version_id,
        document_sha256=sha256_file(path),
        delivery="download",
    )
    return FileResponse(path, filename=name, media_type="application/pdf")


@app.get("/documents/{doc_id}/pages/{page}")
def page_preview(doc_id: str, page: int, version_id: str | None = None, scale: float = 1.4) -> Response:
    path = service.resolve_pdf(doc_id, version_id)
    key = f"{doc_id}-{version_id or 'head'}"
    png = preview_mod.render_page_png(path, page, scale=min(max(scale, 0.4), 2.5), cache_key=key)
    return Response(png, media_type="image/png")


@app.get("/documents/{doc_id}/inspect")
def inspect_document(doc_id: str, version_id: str | None = None) -> dict:
    path = service.resolve_pdf(doc_id, version_id)
    return {"ok": True, "inspect": inspect_mod.inspect_pdf(path)}


@app.get("/documents/{doc_id}/events")
def document_events(doc_id: str) -> dict:
    return {"ok": True, "events": events.list_events(doc_id)}


@app.delete("/documents/{doc_id}")
def delete_document(doc_id: str, purge: bool = False) -> dict:
    return {"ok": True, **service.delete_document(doc_id, purge=purge)}


@app.post("/documents/{doc_id}/restore")
def restore_document(doc_id: str) -> dict:
    return {"ok": True, "document": service.restore_document(doc_id)}


class MergeBody(BaseModel):
    document_ids: list[str]
    version_ids: list[str | None] | None = None


class SplitBody(BaseModel):
    ranges: str
    version_id: str | None = None


class ReorderBody(BaseModel):
    order: list[int]
    version_id: str | None = None


class RotateBody(BaseModel):
    degrees: int = 90
    pages: list[int] | None = None
    version_id: str | None = None


class WatermarkBody(BaseModel):
    text: str
    opacity: float = 0.18
    position: str = "diagonal"
    version_id: str | None = None


class RedactBody(BaseModel):
    rects: list[dict[str, Any]]
    version_id: str | None = None


class AnnotateBody(BaseModel):
    notes: list[dict[str, Any]]
    version_id: str | None = None


class CompressBody(BaseModel):
    version_id: str | None = None


class FieldBody(BaseModel):
    page: int
    x: float
    y: float
    w: float = 0.28
    h: float = 0.08
    signer_id: str | None = None
    label: str = "Signature"


class InviteBody(BaseModel):
    name: str
    email: str | None = None


class ConsentBody(BaseModel):
    typed_name: str
    agreed: bool = False


@app.post("/merge")
def merge(body: MergeBody) -> dict:
    return {"ok": True, "document": service.merge(body.document_ids, version_ids=body.version_ids)}


@app.post("/documents/{doc_id}/split")
def split(doc_id: str, body: SplitBody) -> dict:
    return {"ok": True, "document": service.split(doc_id, body.ranges, version_id=body.version_id)}


@app.post("/documents/{doc_id}/reorder")
def reorder(doc_id: str, body: ReorderBody) -> dict:
    def worker(src: Path, dest: Path) -> None:
        pdfops.reorder_pages(src, dest, body.order)

    return {"ok": True, "document": service.transform(doc_id, "reorder", worker, version_id=body.version_id)}


@app.post("/documents/{doc_id}/rotate")
def rotate(doc_id: str, body: RotateBody) -> dict:
    def worker(src: Path, dest: Path) -> None:
        pdfops.rotate_pages(src, dest, body.degrees, body.pages)

    return {"ok": True, "document": service.transform(doc_id, "rotate", worker, version_id=body.version_id)}


@app.post("/documents/{doc_id}/compress")
def compress(doc_id: str, body: CompressBody | None = None) -> dict:
    version_id = body.version_id if body else None

    def worker(src: Path, dest: Path) -> None:
        pdfops.compress_pdf(src, dest)

    return {"ok": True, "document": service.transform(doc_id, "compress", worker, version_id=version_id)}


@app.post("/documents/{doc_id}/watermark")
def watermark(doc_id: str, body: WatermarkBody) -> dict:
    def worker(src: Path, dest: Path) -> None:
        pdfops.watermark_pdf(src, dest, body.text, opacity=body.opacity, position=body.position)

    return {"ok": True, "document": service.transform(doc_id, "watermark", worker, version_id=body.version_id)}


@app.post("/documents/{doc_id}/redact")
def redact(doc_id: str, body: RedactBody) -> dict:
    def worker(src: Path, dest: Path) -> None:
        pdfops.redact_pdf(src, dest, body.rects)

    return {
        "ok": True,
        "document": service.transform(
            doc_id,
            "redact",
            worker,
            version_id=body.version_id,
            extra={"rects": len(body.rects)},
        ),
    }


@app.post("/documents/{doc_id}/annotate")
def annotate(doc_id: str, body: AnnotateBody) -> dict:
    def worker(src: Path, dest: Path) -> None:
        pdfops.annotate_pdf(src, dest, body.notes)

    return {"ok": True, "document": service.transform(doc_id, "annotate", worker, version_id=body.version_id)}


@app.post("/documents/{doc_id}/ocr")
def ocr(doc_id: str, version_id: str | None = None) -> dict:
    def worker(src: Path, dest: Path) -> dict:
        return ocr_mod.ocr_pdf(src, dest)

    return {"ok": True, "document": service.transform(doc_id, "ocr", worker, version_id=version_id)}


@app.post("/convert")
async def convert(file: UploadFile = File(...), expiry_days: int | None = Form(default=None)) -> dict:
    data = await file.read()
    doc = service.create_from_upload(
        file.filename or "document",
        data,
        expiry_days=expiry_days,
        kind="converted",
    )
    return {"ok": True, "document": doc}


@app.post("/documents/{doc_id}/sign/fields")
def add_field(doc_id: str, body: FieldBody) -> dict:
    return {"ok": True, **service.add_field(doc_id, body.model_dump())}


@app.post("/documents/{doc_id}/sign/invite")
def invite(doc_id: str, body: InviteBody) -> dict:
    return {"ok": True, "invite": service.invite_signer(doc_id, body.name, body.email)}


@app.get("/documents/{doc_id}/sign")
def sign_state(doc_id: str) -> dict:
    return {"ok": True, **service.list_sign_state(doc_id)}


@app.get("/sign/{token}")
def get_invite(token: str) -> dict:
    return {"ok": True, "invite": service.get_signer(token)}


@app.post("/sign/{token}/consent")
def consent(token: str, body: ConsentBody) -> dict:
    return {"ok": True, "invite": service.consent(token, typed_name=body.typed_name, agreed=body.agreed)}


@app.post("/documents/{doc_id}/sign/seal")
def seal(doc_id: str, version_id: str | None = None) -> dict:
    return {"ok": True, "document": service.seal(doc_id, version_id=version_id)}


@app.get("/events")
def all_events(limit: int = Query(default=200, le=500)) -> dict:
    return {"ok": True, "events": events.list_events(limit=limit)}


@app.post("/backup")
def create_backup() -> dict:
    return {"ok": True, "backup": service.make_backup()}


@app.get("/backups")
def backups() -> dict:
    return {"ok": True, "backups": list_backups()}


@app.get("/backups/{backup_id}/download")
def download_backup(backup_id: str) -> FileResponse:
    path = backup_file(backup_id)
    events.record("backup-download", payload={"id": backup_id}, delivery="download")
    return FileResponse(path, filename=path.name, media_type="application/zip")


@app.get("/export")
def export_store() -> FileResponse:
    result = service.make_backup()
    path = Path(result["path"])
    return FileResponse(path, filename=path.name, media_type="application/zip")



