"""Reader : reconnaît le type du fichier et le convertit au format commun (Document).

PDF numérique -> texte du PDF (pdfplumber) ; PDF scanné ou image -> OCR maison ;
Word / Excel -> parseurs directs (ou passage par PDF si `via_pdf=True`)."""

from __future__ import annotations

from pathlib import Path

from veridoc.parsers import SUPPORTED, parse_file
from veridoc.schema import Document

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")


def detect_kind(path: str | Path, doc: Document | None = None) -> str:
    """Type du fichier. Pour un PDF, un document dont TOUS les mots viennent de l'OCR est un scan."""
    ext = Path(path).suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext == ".docx":
        return "docx"
    if ext == ".xlsx":
        return "xlsx"
    if ext == ".pdf":
        words = [w for p in doc.pages for w in p.words] if doc is not None else []
        if doc is not None and words and all(w.confidence is not None for w in words):
            return "pdf-scan"
        return "pdf-digital"
    return "inconnu"


def read(path: str | Path, via_pdf: bool = False) -> tuple[str, Document]:
    """Lit le fichier et renvoie (type, Document au format commun)."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(p)
    if p.suffix.lower() not in SUPPORTED:
        raise ValueError(f"Format non supporté : {p.suffix} (supportés : {', '.join(SUPPORTED)}).")
    doc = parse_file(p, via_pdf=via_pdf)
    return detect_kind(p, doc), doc
