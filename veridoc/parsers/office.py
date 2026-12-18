"""Conversion Word / Excel -> PDF avec LibreOffice, puis le parseur PDF : de VRAIES positions.

Plus fidèle que les positions fabriquées de docx.py / xlsx.py, mais il faut LibreOffice installé
(Fedora : sudo dnf install libreoffice-writer libreoffice-calc). Il recalcule aussi les formules Excel.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from veridoc.parsers.pdf_digital import parse_pdf
from veridoc.schema import Document


def soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def to_pdf(path: str | Path, out_dir: str | Path) -> Path:
    exe = soffice()
    if exe is None:
        raise RuntimeError("LibreOffice introuvable : sudo dnf install libreoffice-writer libreoffice-calc")
    path = Path(path)
    subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(path)],
                   check=True, capture_output=True, timeout=120)
    pdf = Path(out_dir) / f"{path.stem}.pdf"
    if not pdf.exists():
        raise RuntimeError(f"La conversion de {path.name} en PDF a échoué.")
    return pdf


def parse_via_pdf(path: str | Path, keep_pdf_dir: str | Path | None = None, **kw) -> Document:
    out_dir = Path(keep_pdf_dir) if keep_pdf_dir else Path(tempfile.mkdtemp(prefix="veridoc-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = to_pdf(path, out_dir)
    return parse_pdf(pdf, doc_id=kw.pop("doc_id", None) or Path(path).stem, **kw)
