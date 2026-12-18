"""Format commun de VeriDoc.

Tous les types d'entrée (PDF, Word, Excel, image) sont convertis vers ce format :
une liste de pages, chaque page contenant des mots avec leur boîte.
Les boîtes sont normalisées sur une échelle 0–1000, quelle que soit la taille réelle
de la page : le modèle d'extraction ne voit jamais de pixels ni de points PDF.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

BBox = tuple[int, int, int, int]  # (x0, y0, x1, y1), chaque valeur dans [0, 1000]

SCALE = 1000


def normalize_bbox(x0: float, y0: float, x1: float, y1: float, width: float, height: float) -> BBox:
    """Convertit une boîte en pixels (ou points PDF) vers l'échelle 0–1000.

    Corrige aussi les boîtes inversées et les valeurs qui débordent de la page.
    """
    if width <= 0 or height <= 0:
        raise ValueError(f"taille de page invalide : {width}x{height}")
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))

    def clamp(v: float) -> int:
        return max(0, min(SCALE, round(v)))

    return (
        clamp(x0 / width * SCALE),
        clamp(y0 / height * SCALE),
        clamp(x1 / width * SCALE),
        clamp(y1 / height * SCALE),
    )


@dataclass
class Word:
    text: str
    bbox: BBox
    label: str = "O"  # étiquette BIO, ex. "B-TOTAL" ; "O" si inconnue ou hors champ
    confidence: float | None = None  # confiance OCR, None pour un PDF numérique
    cell: str | None = None  # Excel : cellule source, ex. "Factures!C12"

    def __post_init__(self) -> None:
        self.bbox = tuple(int(v) for v in self.bbox)  # type: ignore[assignment]
        if len(self.bbox) != 4:
            raise ValueError(f"bbox doit avoir 4 valeurs : {self.bbox}")
        x0, y0, x1, y1 = self.bbox
        if not (0 <= x0 <= x1 <= SCALE and 0 <= y0 <= y1 <= SCALE):
            raise ValueError(f"bbox hors de l'échelle 0–{SCALE} ou inversée : {self.bbox}")


@dataclass
class Page:
    number: int  # numéro de page, à partir de 1
    width: float  # taille réelle (pixels ou points), utile pour l'affichage
    height: float
    words: list[Word] = field(default_factory=list)
    image_path: str | None = None  # image de la page, si disponible


@dataclass
class Field:
    """Une valeur extraite, reliée aux mots dont elle vient."""

    name: str  # ex. "TOTAL"
    value: str
    page: int
    word_ids: list[int]  # indices des mots dans page.words
    confidence: float | None = None


@dataclass
class Document:
    id: str
    source: str  # "sroie", "cord", "funsd", "synthetic", "user"…
    split: str  # "train", "validation", "test"
    pages: list[Page] = field(default_factory=list)
    fields: list[Field] = field(default_factory=list)

    # --- sérialisation JSONL : un document par ligne ---

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Document:
        pages = [
            Page(
                number=p["number"],
                width=p["width"],
                height=p["height"],
                image_path=p.get("image_path"),
                words=[Word(**w) for w in p["words"]],
            )
            for p in d["pages"]
        ]
        fields = [Field(**f) for f in d.get("fields", [])]
        return cls(id=d["id"], source=d["source"], split=d["split"], pages=pages, fields=fields)


def write_jsonl(docs: Iterable[Document], path: str | Path) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for doc in docs:
            f.write(json.dumps(doc.to_dict(), ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: str | Path) -> Iterator[Document]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield Document.from_dict(json.loads(line))
