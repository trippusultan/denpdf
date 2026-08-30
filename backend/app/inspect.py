from __future__ import annotations

from pathlib import Path

import pikepdf
from pikepdf import Name

from .errors import EngineFault
from .pdfops import open_pdf

STANDARD_FONTS = {
    "Times-Roman",
    "Times-Bold",
    "Times-Italic",
    "Times-BoldItalic",
    "Helvetica",
    "Helvetica-Bold",
    "Helvetica-Oblique",
    "Helvetica-BoldOblique",
    "Courier",
    "Courier-Bold",
    "Courier-Oblique",
    "Courier-BoldOblique",
    "Symbol",
    "ZapfDingbats",
}


def inspect_pdf(path: Path, password: str | None = None) -> dict:
    warnings: list[str] = []
    try:
        pdf = open_pdf(path, password)
    except EngineFault as fault:
        if fault.code == "encrypted":
            return {
                "encrypted": True,
                "open": False,
                "has_forms": False,
                "has_signatures": False,
                "fonts": [],
                "page_count": 0,
                "warnings": [fault.message],
            }
        raise
    try:
        encrypted = bool(getattr(pdf, "is_encrypted", False))
        if encrypted:
            warnings.append("This file was encrypted. Saving a new version will write an unencrypted copy.")

        has_forms = Name.AcroForm in pdf.Root
        if has_forms:
            warnings.append("Form fields are present. Transforming this file may flatten or alter them.")

        has_signatures = _has_signatures(pdf)
        if has_signatures:
            warnings.append(
                "A digital signature dictionary is present. Any new version will break that signature."
            )

        fonts = _font_report(pdf)
        missing = [f["name"] for f in fonts if not f["embedded"] and f["name"] not in STANDARD_FONTS]
        if missing:
            warnings.append(
                "Some fonts are not embedded ("
                + ", ".join(missing[:6])
                + "). Rendering on another machine may substitute glyphs."
            )

        return {
            "encrypted": encrypted,
            "open": True,
            "has_forms": has_forms,
            "has_signatures": has_signatures,
            "fonts": fonts,
            "page_count": len(pdf.pages),
            "warnings": warnings,
        }
    finally:
        pdf.close()


def _has_signatures(pdf: pikepdf.Pdf) -> bool:
    try:
        acro = pdf.Root.get(Name.AcroForm)
        if acro is None:
            return False
        fields = acro.get(Name.Fields) or []
        for field in fields:
            ft = field.get(Name.FT) if hasattr(field, "get") else None
            if ft == Name.Sig or ft == Name("/Sig"):
                return True
        sig_flags = acro.get(Name.SigFlags)
        return bool(sig_flags)
    except Exception:
        return False


def _font_report(pdf: pikepdf.Pdf) -> list[dict]:
    seen: dict[str, dict] = {}
    for page in pdf.pages:
        resources = page.get("/Resources") or {}
        fonts = resources.get("/Font") or {}
        try:
            items = fonts.items()
        except Exception:
            continue
        for key, font in items:
            name = _font_name(font, key)
            embedded = _is_embedded(font) or name in STANDARD_FONTS
            if name not in seen:
                seen[name] = {"name": name, "embedded": embedded}
            elif embedded:
                seen[name]["embedded"] = True
    return list(seen.values())


def _font_name(font, key) -> str:
    try:
        base = font.get(Name.BaseFont)
        if base:
            return str(base).lstrip("/")
    except Exception:
        pass
    return str(key).lstrip("/")


def _is_embedded(font) -> bool:
    try:
        if Name.FontDescriptor in font:
            desc = font[Name.FontDescriptor]
            for key in (
                Name.FontFile,
                Name.FontFile2,
                Name.FontFile3,
                Name("/FontFile"),
                Name("/FontFile2"),
                Name("/FontFile3"),
            ):
                if key in desc:
                    return True
        if Name.DescendantFonts in font:
            descendants = font[Name.DescendantFonts]
            for child in descendants:
                if _is_embedded(child):
                    return True
    except Exception:
        return False
    return False
