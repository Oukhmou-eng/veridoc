"""CORD v2 (naver-clova-ix/cord-v2) : reçus avec annotations par ligne.

Chaque enregistrement a un champ `ground_truth` (texte JSON) qui contient :
    meta.image_size = {"width": W, "height": H}
    valid_line = [{"category": "menu.nm", "group_id": 3,
                   "words": [{"text": "...", "quad": {"x1":…, "y1":…, … "x4":…, "y4":…},
                              "is_key": 0, "row_id": 1}, ...]}, ...]
Les mots `is_key=1` (par exemple le mot « TOTAL ») sont des libellés, pas des valeurs : ils reçoivent "O".
"""

from __future__ import annotations

import json

from veridoc.datasets.common import fields_from_labels, make_words
from veridoc.labels import CORD_MAP
from veridoc.schema import Document, Page


def quad_to_bbox(q: dict) -> tuple[float, float, float, float]:
    xs = [q[f"x{i}"] for i in range(1, 5)]
    ys = [q[f"y{i}"] for i in range(1, 5)]
    return min(xs), min(ys), max(xs), max(ys)


def convert_cord(record: dict, split: str, index: int) -> Document:
    gt = record["ground_truth"]
    gt = json.loads(gt) if isinstance(gt, str) else gt
    size = gt["meta"]["image_size"]
    width, height = size["width"], size["height"]

    texts, boxes, labels = [], [], []
    for line in gt["valid_line"]:
        field = CORD_MAP.get(line["category"])
        first = True
        for w in line["words"]:
            if field is None or w.get("is_key"):
                label = "O"
            else:
                label = f"{'B' if first else 'I'}-{field}"
                first = False
            texts.append(w["text"])
            boxes.append(quad_to_bbox(w["quad"]))
            labels.append(label)

    # On garde l'ordre des lignes d'annotation : trier les mots ici casserait la continuité
    # B-/I- d'un champ sur deux lignes. Le tri en ordre de lecture se fait en phase 2.
    words = make_words(texts, boxes, labels, width, height)
    page = Page(number=1, width=width, height=height, words=words)
    return Document(id=f"cord-{split}-{index}", source="cord", split=split,
                    pages=[page], fields=fields_from_labels(page))
