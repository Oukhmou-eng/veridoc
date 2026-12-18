from __future__ import annotations

from veridoc.labels import spans
from veridoc.schema import SCALE, Field, Page, Word, normalize_bbox


def to_scale(bbox, width: float | None, height: float | None) -> tuple[int, int, int, int]:
    """Ramène une boîte à l'échelle 0–1000.

    Certains jeux Hugging Face sont déjà normalisés (valeurs ≤ 1000) ; d'autres sont en pixels.
    Si la taille de l'image est connue, on normalise toujours depuis les pixels.
    """
    x0, y0, x1, y1 = bbox
    if width and height:
        return normalize_bbox(x0, y0, x1, y1, width, height)
    if max(bbox) > SCALE:
        raise ValueError(f"boîte en pixels {bbox} mais taille d'image inconnue")
    return normalize_bbox(x0, y0, x1, y1, SCALE, SCALE)


def fields_from_labels(page: Page) -> list[Field]:
    """Construit les champs (valeur + mots sources) à partir des étiquettes BIO des mots."""
    labels = [w.label for w in page.words]
    return [
        Field(
            name=name,
            value=" ".join(page.words[i].text for i in range(a, b)),
            page=page.number,
            word_ids=list(range(a, b)),
        )
        for name, a, b in spans(labels)
    ]


def make_words(texts, bboxes, labels, width=None, height=None) -> list[Word]:
    words = []
    for text, box, label in zip(texts, bboxes, labels, strict=True):
        text = str(text).strip()
        if text:
            words.append(Word(text=text, bbox=to_scale(box, width, height), label=label))
    return words
