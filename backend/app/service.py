from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import backup as backup_mod
from . import convert as convert_mod
from . import events
from . import inspect as inspect_mod
from . import ocr as ocr_mod
from . import pdfops
from . import preview as preview_mod
from .config import settings
from .db import execute, fetchall, fetchone, jsonb
from .errors import EngineFault
from .names import is_office_name, is_pdf_name, safe_filename
from .store import (
    copy_new,
    ensure_store,
    is_locked,
    lock_original,
    original_dir,
    original_pdf,
    purge_trash,
    sha256_file,
    trash_document,
    version_path,
    write_new,
)


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def serialize(row: dict | None) -> dict | None:
    if not row:
        return None
    return {k: _iso(v) for k, v in row.items()}


def tools() -> dict:
    store = ensure_store()
    store.mkdir(parents=True, exist_ok=True)
    writable = store.exists()
    return {
        "ok": True,
        "postgres": True,
        "store": writable,
        "store_path": str(store),
        **convert_mod.tools_status(),
        "low_stakes_warning": (
            "denPDF is for low-stakes personal documents. It is not a qualified "
            "electronic signature, not identity verification, and not a substitute "
            "for a lawyer, notary, or regulated signing service."
        ),
    }


def create_from_upload(
    filename: str,
    data: bytes,
    *,
    expiry_days: int | None = None,
    kind: str | None = None,
) -> dict:
    if len(data) > settings.max_upload_bytes:
        raise EngineFault(
            f"File exceeds the {settings.denpdf_max_upload_mb} MB upload limit.",
            status=413,
            code="too_large",
        )
    safe = safe_filename(filename)
    doc_id = _id("doc")
    dest_dir = original_dir(doc_id)
    source_path = dest_dir / f"source{Path(safe).suffix.lower()}"
    write_new(source_path, data)
    lock_original(source_path)

    pdf_path = original_pdf(doc_id)
    warnings: list[str] = []
    suffix = Path(safe).suffix.lower()
    if suffix == ".pdf":
        copy_new(source_path, pdf_path)
    else:
        result = convert_mod.convert_to_pdf(source_path, pdf_path)
        warnings.extend(result.get("warnings") or [])
    lock_original(pdf_path)

    pages = pdfops.page_count(pdf_path)
    digest = sha256_file(pdf_path)
    days = settings.denpdf_default_expiry_days if expiry_days is None else expiry_days
    expires = _now() + timedelta(days=days) if days and days > 0 else None
    execute(
        """
        insert into documents (
          id, original_name, safe_name, expires_at, page_count, byte_size, sha256, kind, notes
        ) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            doc_id,
            filename,
            safe,
            expires,
            pages,
            pdf_path.stat().st_size,
            digest,
            kind or ("pdf" if is_pdf_name(safe) else "converted"),
            None,
        ),
    )
    events.record(
        "ingest",
        document_id=doc_id,
        payload={"filename": safe, "bytes": len(data), "warnings": warnings},
        document_sha256=digest,
        delivery="local-store",
    )
    doc = get_document(doc_id)
    assert doc
    doc["warnings"] = warnings
    doc["inspect"] = inspect_mod.inspect_pdf(pdf_path)
    return doc


def create_blank(title: str = "Untitled") -> dict:
    doc_id = _id("doc")
    pdf_path = original_pdf(doc_id)
    pdfops.make_blank_pdf(pdf_path, title=title)
    lock_original(pdf_path)
    digest = sha256_file(pdf_path)
    days = settings.denpdf_default_expiry_days
    expires = _now() + timedelta(days=days) if days else None
    execute(
        """
        insert into documents (
          id, original_name, safe_name, expires_at, page_count, byte_size, sha256, kind
        ) values (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (doc_id, f"{title}.pdf", safe_filename(f"{title}.pdf"), expires, 1, pdf_path.stat().st_size, digest, "blank"),
    )
    events.record("compose", document_id=doc_id, document_sha256=digest)
    doc = get_document(doc_id)
    assert doc
    return doc


def get_document(doc_id: str) -> dict | None:
    row = fetchone("select * from documents where id = %s", (doc_id,))
    if not row:
        return None
    versions = fetchall(
        "select * from versions where document_id = %s order by created_at desc",
        (doc_id,),
    )
    data = serialize(row) or {}
    data["versions"] = [serialize(v) for v in versions]
    data["expired"] = bool(row["expires_at"] and row["expires_at"] < _now())
    data["original_immutable"] = is_locked(original_pdf(doc_id))
    return data


def list_documents(*, include_deleted: bool = False) -> list[dict]:
    if include_deleted:
        rows = fetchall("select * from documents order by created_at desc")
    else:
        rows = fetchall(
            "select * from documents where deleted_at is null order by created_at desc"
        )
    out = []
    for row in rows:
        item = serialize(row) or {}
        item["expired"] = bool(row["expires_at"] and row["expires_at"] < _now())
        item["original_immutable"] = is_locked(original_pdf(row["id"]))
        versions = fetchall(
            "select * from versions where document_id = %s order by created_at desc",
            (row["id"],),
        )
        item["versions"] = [serialize(v) for v in versions]
        out.append(item)
    return out


def resolve_pdf(doc_id: str, version_id: str | None = None) -> Path:
    doc = get_document(doc_id)
    if not doc:
        raise EngineFault("Document not found.", status=404, code="not_found")
    if doc.get("deleted_at"):
        raise EngineFault("Document is in the trash.", status=410, code="deleted")
    if version_id:
        path = version_path(doc_id, version_id)
        if not path.exists():
            raise EngineFault("Version file is missing.", status=404, code="not_found")
        return path
    versions = doc.get("versions") or []
    if versions:
        path = version_path(doc_id, versions[0]["id"])
        if path.exists():
            return path
    path = original_pdf(doc_id)
    if not path.exists():
        raise EngineFault("Original file is missing.", status=404, code="not_found")
    return path


def add_version(
    doc_id: str,
    operation: str,
    dest: Path,
    *,
    warnings: list[str] | None = None,
    source_version_id: str | None = None,
    extra: dict | None = None,
) -> dict:
    doc = get_document(doc_id)
    if not doc:
        raise EngineFault("Document not found.", status=404, code="not_found")
    version_id = _id("ver")
    final = version_path(doc_id, version_id)
    if dest.resolve() != final.resolve():
        copy_new(dest, final)
        if dest.exists() and dest.resolve() != final.resolve():
            try:
                dest.unlink()
            except OSError:
                pass
    pages = pdfops.page_count(final)
    digest = sha256_file(final)
    name = f"{Path(doc['safe_name']).stem}-{operation}-{version_id[-6:]}.pdf"
    execute(
        """
        insert into versions (
          id, document_id, operation, output_name, rel_path, sha256,
          page_count, byte_size, warnings, source_version_id
        ) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            version_id,
            doc_id,
            operation,
            name,
            f"versions/{doc_id}/{version_id}.pdf",
            digest,
            pages,
            final.stat().st_size,
            jsonb(warnings or []),
            source_version_id,
        ),
    )
    events.record(
        operation,
        document_id=doc_id,
        version_id=version_id,
        payload={"warnings": warnings or [], **(extra or {})},
        document_sha256=doc["sha256"],
        output_sha256=digest,
        delivery="local-store",
    )
    return get_document(doc_id) | {"latest_version_id": version_id, "warnings": warnings or []}


def transform(
    doc_id: str,
    operation: str,
    worker,
    *,
    version_id: str | None = None,
    extra: dict | None = None,
) -> dict:
    src = resolve_pdf(doc_id, version_id)
    original = original_pdf(doc_id)
    original_bytes = original.read_bytes()
    dest = version_path(doc_id, _id("tmp"))
    warnings: list[str] = []
    result = worker(src, dest)
    if isinstance(result, dict):
        warnings.extend(result.get("warnings") or [])
    if original.read_bytes() != original_bytes:
        raise EngineFault("Original was modified during transform.", status=500, code="integrity")
    inspect = inspect_mod.inspect_pdf(dest)
    warnings.extend(inspect.get("warnings") or [])
    doc = add_version(doc_id, operation, dest, warnings=warnings, extra=extra)
    doc["inspect"] = inspect
    return doc


def merge(document_ids: list[str], *, version_ids: list[str | None] | None = None) -> dict:
    if len(document_ids) < 2:
        raise EngineFault("Select at least two documents to merge.", code="invalid")
    paths = []
    hashes = []
    for i, doc_id in enumerate(document_ids):
        vid = version_ids[i] if version_ids and i < len(version_ids) else None
        path = resolve_pdf(doc_id, vid)
        paths.append(path)
        hashes.append(sha256_file(path))
    dest_id = _id("doc")
    dest = original_pdf(dest_id)
    pages = pdfops.merge_pdfs(paths, dest)
    lock_original(dest)
    digest = sha256_file(dest)
    days = settings.denpdf_default_expiry_days
    expires = _now() + timedelta(days=days) if days else None
    execute(
        """
        insert into documents (
          id, original_name, safe_name, expires_at, page_count, byte_size, sha256, kind
        ) values (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            dest_id,
            "merged.pdf",
            "merged.pdf",
            expires,
            pages,
            dest.stat().st_size,
            digest,
            "merged",
        ),
    )
    events.record(
        "merge",
        document_id=dest_id,
        payload={"sources": document_ids, "source_hashes": hashes},
        output_sha256=digest,
    )
    for src_id, src_hash in zip(document_ids, hashes, strict=False):
        events.record(
            "merge-source",
            document_id=src_id,
            payload={"merged_into": dest_id},
            document_sha256=src_hash,
        )
    doc = get_document(dest_id)
    assert doc
    doc["inspect"] = inspect_mod.inspect_pdf(dest)
    return doc


def split(doc_id: str, spec: str, *, version_id: str | None = None) -> dict:
    src = resolve_pdf(doc_id, version_id)
    total = pdfops.page_count(src)
    indexes = pdfops.parse_ranges(spec, total)
    dest = version_path(doc_id, _id("tmp"))
    pdfops.extract_pages(src, dest, indexes)
    return add_version(
        doc_id,
        "split",
        dest,
        extra={"range": spec, "pages": [i + 1 for i in indexes]},
        warnings=inspect_mod.inspect_pdf(dest).get("warnings") or [],
    )


def delete_document(doc_id: str, *, purge: bool = False) -> dict:
    doc = get_document(doc_id)
    if not doc:
        raise EngineFault("Document not found.", status=404, code="not_found")
    if purge:
        trash_document(doc_id)
        purge_trash(doc_id)
        execute("delete from documents where id = %s", (doc_id,))
        events.record("purge", document_id=doc_id, delivery="deleted")
        return {"ok": True, "purged": True}
    execute("update documents set deleted_at = now() where id = %s", (doc_id,))
    trash_document(doc_id)
    events.record("delete", document_id=doc_id, delivery="trash")
    return {"ok": True, "purged": False}


def restore_document(doc_id: str) -> dict:
    row = fetchone("select * from documents where id = %s", (doc_id,))
    if not row:
        raise EngineFault("Document not found.", status=404, code="not_found")
    trash = settings.store / "trash" / doc_id
    if trash.exists():
        orig = trash / "originals"
        vers = trash / "versions"
        prev = trash / "previews"
        if orig.exists():
            orig.rename(settings.store / "originals" / doc_id)
        if vers.exists():
            vers.rename(settings.store / "versions" / doc_id)
        if prev.exists():
            prev.rename(settings.store / "previews" / doc_id)
    execute("update documents set deleted_at = null where id = %s", (doc_id,))
    events.record("restore", document_id=doc_id)
    doc = get_document(doc_id)
    assert doc
    return doc


def invite_signer(doc_id: str, name: str, email: str | None = None) -> dict:
    if not get_document(doc_id):
        raise EngineFault("Document not found.", status=404, code="not_found")
    signer_id = _id("sig")
    token = secrets.token_urlsafe(24)
    execute(
        """
        insert into signers (id, document_id, name, email, token)
        values (%s, %s, %s, %s, %s)
        """,
        (signer_id, doc_id, name.strip(), (email or "").strip() or None, token),
    )
    events.record(
        "invite-signer",
        document_id=doc_id,
        payload={"signer_id": signer_id, "name": name, "delivery": "local-link"},
        delivery="local-link",
    )
    return {
        "id": signer_id,
        "token": token,
        "name": name,
        "email": email,
        "invite_path": f"/?invite={token}",
        "notice": "Share this local link. denPDF does not send email and does not verify identity.",
    }


def add_field(doc_id: str, body: dict) -> dict:
    if not get_document(doc_id):
        raise EngineFault("Document not found.", status=404, code="not_found")
    field_id = _id("fld")
    execute(
        """
        insert into signature_fields (id, document_id, signer_id, page, x, y, w, h, label)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            field_id,
            doc_id,
            body.get("signer_id"),
            int(body["page"]),
            float(body["x"]),
            float(body["y"]),
            float(body.get("w", 0.28)),
            float(body.get("h", 0.08)),
            body.get("label") or "Signature",
        ),
    )
    events.record("place-field", document_id=doc_id, payload={"field_id": field_id})
    return list_sign_state(doc_id)


def list_sign_state(doc_id: str) -> dict:
    signers = [serialize(r) for r in fetchall("select * from signers where document_id = %s order by invited_at", (doc_id,))]
    fields = [serialize(r) for r in fetchall("select * from signature_fields where document_id = %s", (doc_id,))]
    return {"signers": signers, "fields": fields}


def consent(token: str, *, typed_name: str, agreed: bool) -> dict:
    if not agreed:
        raise EngineFault("Consent is required to apply a local acknowledgement.", code="consent_required")
    signer = fetchone("select * from signers where token = %s", (token,))
    if not signer:
        raise EngineFault("Invite not found.", status=404, code="not_found")
    text = (
        "I understand this is a low-stakes local acknowledgement recorded by denPDF, "
        "not a qualified electronic signature, and that denPDF does not verify my identity."
    )
    execute(
        """
        update signers
        set consented_at = now(), signed_at = now(), consent_text = %s, name = %s
        where id = %s
        """,
        (text, typed_name.strip() or signer["name"], signer["id"]),
    )
    events.record(
        "consent",
        document_id=signer["document_id"],
        payload={"signer_id": signer["id"], "typed_name": typed_name},
        delivery="local-consent",
    )
    return get_signer(token)


def get_signer(token: str) -> dict:
    signer = fetchone("select * from signers where token = %s", (token,))
    if not signer:
        raise EngineFault("Invite not found.", status=404, code="not_found")
    data = serialize(signer) or {}
    data["document"] = get_document(signer["document_id"])
    data["fields"] = [
        serialize(r)
        for r in fetchall(
            "select * from signature_fields where document_id = %s and (signer_id = %s or signer_id is null)",
            (signer["document_id"], signer["id"]),
        )
    ]
    data["consent_copy"] = (
        "I understand this is a low-stakes local acknowledgement recorded by denPDF, "
        "not a qualified electronic signature, and that denPDF does not verify my identity."
    )
    return data


def seal(doc_id: str, *, version_id: str | None = None) -> dict:
    state = list_sign_state(doc_id)
    signers = state["signers"] or []
    if not signers:
        raise EngineFault("Invite at least one signer before sealing.", code="invalid")
    pending = [s for s in signers if not s.get("consented_at")]
    if pending:
        raise EngineFault(
            "Every invited signer must record consent before the PDF can be sealed.",
            code="consent_required",
            details={"pending": [s["name"] for s in pending]},
        )
    src = resolve_pdf(doc_id, version_id)
    dest = version_path(doc_id, _id("tmp"))
    fields = []
    for field in state["fields"] or []:
        signer = next((s for s in signers if s["id"] == field.get("signer_id")), signers[0])
        fields.append(
            {
                **field,
                "signed_name": signer.get("name"),
                "consented_at": str(signer.get("consented_at") or ""),
            }
        )
    pdfops.stamp_signature_fields(src, dest, fields)
    digest = sha256_file(dest)
    sealed = version_path(doc_id, _id("tmp2"))
    pdfops.write_seal_metadata(dest, sealed, digest)
    final_digest = sha256_file(sealed)
    doc = add_version(
        doc_id,
        "seal",
        sealed,
        extra={"seal": final_digest, "signers": [s["name"] for s in signers]},
        warnings=[
            "Sealed locally with a SHA-256 hash. This is not a qualified electronic signature."
        ],
    )
    events.record(
        "seal",
        document_id=doc_id,
        version_id=doc.get("latest_version_id"),
        payload={"seal": final_digest},
        output_sha256=final_digest,
        delivery="sealed-local",
    )
    doc["seal"] = final_digest
    return doc


def make_backup() -> dict:
    result = backup_mod.create_backup()
    events.record("backup", payload=result, delivery="local-zip")
    return result
