"""Parseurs : chaque format d'entrée vers le format commun (voir schema.py)."""

from __future__ import annotations

from pathlib import Path

from veridoc.schema import Document

SUPPORTED = (".pdf", ".docx", ".xlsx", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")


def parse_file(path: str | Path, via_pdf: bool = False, ocr: bool = False) -> Document:
    """Lit n'importe quel fichier supporté. via_pdf=True : Word/Excel convertis en PDF par LibreOffice.

    Photos / scans : OCR. PDF : texte du PDF, ou OCR s'il n'a pas de texte (scan) ou si ocr=True."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in SUPPORTED[3:]:
        from veridoc.ocr.pipeline import ocr_file
        return ocr_file(path)
    if ext == ".pdf":
        from veridoc.parsers.pdf_digital import parse_pdf
        doc = parse_pdf(path)
        if ocr or not any(p.words for p in doc.pages):
            from veridoc.ocr.pipeline import ocr_file
            return ocr_file(path)
        return doc
    if ext in (".docx", ".xlsx") and via_pdf:
        from veridoc.parsers.office import parse_via_pdf
        return parse_via_pdf(path)
    if ext == ".docx":
        from veridoc.parsers.docx import parse_docx
        return parse_docx(path)
    if ext == ".xlsx":
        from veridoc.parsers.xlsx import parse_xlsx
        return parse_xlsx(path)
    raise ValueError(f"Format non supporté : {ext} (supportés : {', '.join(SUPPORTED)}).")
