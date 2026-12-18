"""Parseur de PDF numériques : récupère les mots et leurs boîtes avec pdfplumber.

Aucun modèle ici : un PDF numérique contient déjà le texte et sa position.
"""

from __future__ import annotations

from pathlib import Path

import pdfplumber

from veridoc.schema import Document, Page, Word, normalize_bbox


def parse_pdf(path: str | Path, doc_id: str | None = None, split: str = "inference",
              source: str = "user") -> Document:
    path = Path(path)
    pages = []
    with pdfplumber.open(path) as pdf:
        for i, p in enumerate(pdf.pages, start=1):
            words = [
                Word(text=w["text"], bbox=normalize_bbox(w["x0"], w["top"], w["x1"], w["bottom"],
                                                         p.width, p.height))
                for w in p.extract_words(keep_blank_chars=False, use_text_flow=False)
            ]
            pages.append(Page(number=i, width=float(p.width), height=float(p.height), words=words))
    return Document(id=doc_id or path.stem, source=source, split=split, pages=pages)
