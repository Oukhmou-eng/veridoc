"""Extractor : fait tourner le modèle d'extraction (v19) et recolle les morceaux de champs coupés.

Aucune décision ici : le modèle lit et propose des champs avec leur confiance calibrée ;
le Verifier décide ensuite quoi en faire."""

from __future__ import annotations

from veridoc.extraction.assemble import merge_multiline
from veridoc.extraction.infer import ExtractedField
from veridoc.schema import Document


def extract_fields(extractor, doc: Document) -> list[ExtractedField]:
    """Champs extraits du document, fusionnés (multi-lignes) et ordonnés."""
    return merge_multiline(extractor.extract(doc))
