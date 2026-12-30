"""Extractor : lecture des champs, deuxième avis éventuel et fusion des fragments.

Aucune décision ici : le modèle lit et propose des champs avec leur confiance calibrée ;
le Verifier décide ensuite quoi en faire."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from veridoc.extraction.assemble import merge_multiline
from veridoc.extraction.infer import ExtractedField, Extractor
from veridoc.extraction.resolve import resolve_fields
from veridoc.extraction.second_opinion import second_opinion
from veridoc.schema import Document


@lru_cache(maxsize=2)
def _secondary(path: Path) -> Extractor:
    return Extractor(path)


def extract_fields(extractor, doc: Document, secondary: Path | None = None) -> list[ExtractedField]:
    """Champs extraits du document, fusionnés (multi-lignes) et ordonnés."""
    fields = merge_multiline(extractor.extract(doc))
    if secondary is not None:
        fields = second_opinion(doc, fields, lambda: merge_multiline(_secondary(secondary).extract(doc)))
    return resolve_fields(doc, fields)
