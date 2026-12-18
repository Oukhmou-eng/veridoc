"""XFUND (partie française) : formulaires réels en français, annotés comme FUNSD.

Source officielle : https://github.com/doc-analysis/XFUND (fichiers fr.train.json, fr.val.json).
Structure : {"documents": [{"id", "img": {"fname", "width", "height"},
             "document": [{"label": "question|answer|header|other", "box", "text",
                           "words": [{"box": [x0, y0, x1, y1], "text"}], ...}]}]}
Les boîtes sont en pixels : on normalise avec la taille de l'image.
"""

from __future__ import annotations

from veridoc.datasets.common import fields_from_labels, make_words
from veridoc.labels import FUNSD_MAP
from veridoc.schema import Document, Page


def convert_xfund(doc: dict, split: str, image_dir: str | None = None) -> Document:
    width, height = doc["img"]["width"], doc["img"]["height"]
    texts, boxes, labels = [], [], []
    for entity in doc["document"]:
        field = FUNSD_MAP.get(entity["label"].upper())
        for i, w in enumerate(entity["words"]):
            if not w["text"].strip():
                continue
            texts.append(w["text"])
            boxes.append(w["box"])
            labels.append("O" if field is None else f"{'B' if i == 0 else 'I'}-{field}")
    # un premier mot vide aurait sauté le B- : on corrige la séquence
    for i, lab in enumerate(labels):
        if lab.startswith("I-") and (i == 0 or labels[i - 1][2:] != lab[2:]):
            labels[i] = "B-" + lab[2:]
    page = Page(number=1, width=width, height=height,
                words=make_words(texts, boxes, labels, width, height),
                image_path=f"{image_dir}/{doc['img']['fname']}" if image_dir else None)
    return Document(id=f"xfund-fr-{split}-{doc['id']}", source="xfund-fr", split=split,
                    pages=[page], fields=fields_from_labels(page))
