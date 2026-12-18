"""Stockage des annotations : un fichier JSON de travail par document, et un export JSONL au format commun.

data/annotations/
  work/<nom>.json        état de travail (mots, étiquettes, split, fait / pas fait)
  images/<nom>_p1.png    image de chaque page
  real-fr.jsonl          export : les documents marqués « fait », prêts pour l'entraînement
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from veridoc.datasets.common import fields_from_labels
from veridoc.labels import LABEL2ID
from veridoc.schema import Document, write_jsonl

SOURCE = "real-fr"


def default_split(stem: str, test_share: float = 0.2) -> str:
    bucket = int(hashlib.sha1(stem.encode()).hexdigest()[:8], 16) % 100
    return "test" if bucket < test_share * 100 else "train"


class Store:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.work = self.root / "work"
        self.images = self.root / "images"
        self.work.mkdir(parents=True, exist_ok=True)
        self.images.mkdir(parents=True, exist_ok=True)
        self.export_path = self.root / f"{SOURCE}.jsonl"

    def path(self, stem: str) -> Path:
        return self.work / f"{stem}.json"

    def exists(self, stem: str) -> bool:
        return self.path(stem).exists()

    def save_new(self, stem: str, doc: Document, images: list[str]) -> None:
        state = {
            "stem": stem,
            "split": default_split(stem),
            "done": False,
            "source_file": doc.id,
            "pages": [
                {
                    "width": p.width,
                    "height": p.height,
                    "image": images[i] if i < len(images) else None,
                    "words": [
                        {"text": w.text, "bbox": list(w.bbox), "label": w.label, "cell": w.cell}
                        for w in p.words
                    ],
                }
                for i, p in enumerate(doc.pages)
            ],
        }
        self.path(stem).write_text(json.dumps(state, ensure_ascii=False))

    def load(self, stem: str) -> dict:
        return json.loads(self.path(stem).read_text())

    def list(self) -> list[dict]:
        out = []
        for p in sorted(self.work.glob("*.json")):
            s = json.loads(p.read_text())
            out.append({"stem": s["stem"], "done": s["done"], "split": s["split"], "pages": len(s["pages"])})
        return out

    def update(self, stem: str, labels: list[list[str]], split: str, done: bool) -> None:
        state = self.load(stem)
        if len(labels) != len(state["pages"]):
            raise ValueError("nombre de pages différent")
        for page, labs in zip(state["pages"], labels, strict=True):
            if len(labs) != len(page["words"]):
                raise ValueError("nombre de mots différent")
            for w, lab in zip(page["words"], labs, strict=True):
                if lab not in LABEL2ID:
                    raise ValueError(f"étiquette inconnue : {lab}")
                w["label"] = lab
        state["split"] = split if split in ("train", "test") else state["split"]
        state["done"] = bool(done)
        self.path(stem).write_text(json.dumps(state, ensure_ascii=False))
        self.export()

    def to_document(self, state: dict) -> Document:
        doc = Document.from_dict(
            {
                "id": f"{SOURCE}-{state['stem']}",
                "source": SOURCE,
                "split": state["split"],
                "pages": [
                    {
                        "number": i + 1,
                        "width": p["width"],
                        "height": p["height"],
                        "image_path": p["image"],
                        "words": p["words"],
                    }
                    for i, p in enumerate(state["pages"])
                ],
            }
        )
        for page in doc.pages:
            doc.fields += fields_from_labels(page)
        return doc

    def export(self) -> int:
        """Réécrit l'export avec tous les documents marqués « fait »."""
        docs = [self.to_document(json.loads(p.read_text())) for p in sorted(self.work.glob("*.json"))]
        return write_jsonl([d for d in docs if self._done(d)], self.export_path)

    def _done(self, doc: Document) -> bool:
        return self.load(doc.id.removeprefix(f"{SOURCE}-"))["done"]
