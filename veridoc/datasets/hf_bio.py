"""SROIE et FUNSD : versions Hugging Face déjà découpées en mots + boîtes + étiquettes BIO.

Exemple d'enregistrement attendu (darentang/sroie, nielsr/funsd) :
    {"id": "0", "words": [...], "bboxes": [[x0, y0, x1, y1], ...],
     "ner_tags": [3, 4, 0, ...], "image_path": "..."}
`ner_tags` sont des entiers ; les noms viennent des métadonnées du jeu (`label_names`).
"""

from __future__ import annotations

from veridoc.datasets.common import fields_from_labels, make_words
from veridoc.labels import FUNSD_MAP, SROIE_MAP, map_bio
from veridoc.schema import Document, Page


def convert(record: dict, label_names: list[str], mapping: dict[str, str], source: str,
            split: str, width: float | None = None, height: float | None = None) -> Document:
    tags = [label_names[t] if isinstance(t, int) else t for t in record["ner_tags"]]
    labels = [map_bio(t, mapping) for t in tags]
    words = make_words(record["words"], record["bboxes"], labels, width, height)
    page = Page(number=1, width=width or 1000, height=height or 1000, words=words,
                image_path=record.get("image_path"))
    return Document(id=f"{source}-{split}-{record['id']}", source=source, split=split,
                    pages=[page], fields=fields_from_labels(page))


def convert_sroie(record: dict, label_names: list[str], split: str, **kw) -> Document:
    return convert(record, label_names, SROIE_MAP, "sroie", split, **kw)


def convert_funsd(record: dict, label_names: list[str], split: str, **kw) -> Document:
    return convert(record, label_names, FUNSD_MAP, "funsd", split, **kw)
