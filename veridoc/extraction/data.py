"""Jeu de données PyTorch : documents JSONL -> fenêtres encodées -> tenseurs."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import torch
from tokenizers import Tokenizer
from torch.utils.data import Dataset

from veridoc.schema import Document, read_jsonl
from veridoc.tokenizer.encode import Encoded, encode_page


class WindowDataset(Dataset):
    """Toutes les fenêtres (≤ max_length tokens) de toutes les pages des documents donnés.

    Garde aussi, pour chaque fenêtre, (index du document, numéro de page) pour l'évaluation.
    """

    def __init__(self, docs: Iterable[Document], tok: Tokenizer, max_length: int = 512, stride: int = 128,
                 augment: dict | None = None):
        self.docs = list(docs)
        self.augment = augment or {}
        self.vocab_size = tok.get_vocab_size()
        self.windows: list[Encoded] = []
        self.origin: list[tuple[int, int]] = []
        for d_idx, doc in enumerate(self.docs):
            for p_idx, page in enumerate(doc.pages):
                for enc in encode_page(tok, page, max_length, stride):
                    self.windows.append(enc)
                    self.origin.append((d_idx, p_idx))

    def __len__(self) -> int:
        return len(self.windows)

    def __getitem__(self, i: int) -> dict[str, torch.Tensor]:
        e = self.windows[i]
        ids = torch.tensor(e.input_ids, dtype=torch.long)
        boxes = torch.tensor(e.bboxes, dtype=torch.long)
        if self.augment:
            real = torch.tensor([w is not None for w in e.word_ids])
            ids, boxes = augment_window(ids, boxes, real, self.vocab_size, **self.augment)
        return {
            "input_ids": ids,
            "bboxes": boxes,
            "attention_mask": torch.tensor(e.attention_mask, dtype=torch.long),
            "labels": torch.tensor(e.labels, dtype=torch.long),
            "index": torch.tensor(i),
        }


def augment_window(ids: torch.Tensor, boxes: torch.Tensor, real: torch.Tensor, vocab_size: int,
                   scale: float = 0.1, shift: int = 60, jitter: int = 4, token_noise: float = 0.0,
                   n_special: int = 5) -> tuple[torch.Tensor, torch.Tensor]:
    """Perturbations aléatoires, à chaque passage, pour que le modèle ne s'attache pas aux positions
    exactes du générateur :
    - toute la page est zoomée (±scale) et décalée (±shift, sur l'échelle 0–1000) : marges différentes ;
    - chaque boîte bouge un peu (±jitter) : imprécisions d'un vrai PDF ou d'un OCR ;
    - token_noise : une petite part des tokens remplacés au hasard (fautes d'OCR, mots inconnus).
    Les étiquettes ne changent pas. Les tokens spéciaux ([CLS], [SEP], [PAD]) ne sont pas touchés."""
    boxes = boxes.clone().float()
    sx, sy = 1 + (torch.rand(2) * 2 - 1) * scale
    dx, dy = (torch.rand(2) * 2 - 1) * shift
    xs, ys = boxes[real][:, [0, 2]], boxes[real][:, [1, 3]]
    xs = xs * sx + dx + torch.randint(-jitter, jitter + 1, xs.shape)
    ys = ys * sy + dy + torch.randint(-jitter, jitter + 1, ys.shape)
    new = torch.stack([xs[:, 0], ys[:, 0], xs[:, 1], ys[:, 1]], -1).round().clamp(0, 1000)
    # garder x0 <= x1 et y0 <= y1 après le bruit
    new[:, 2] = torch.maximum(new[:, 0], new[:, 2])
    new[:, 3] = torch.maximum(new[:, 1], new[:, 3])
    boxes[real] = new
    ids = ids.clone()
    if token_noise > 0:
        hit = real & (torch.rand(ids.shape) < token_noise)
        ids[hit] = torch.randint(n_special, vocab_size, (int(hit.sum()),))
    return ids, boxes.long()


def oversample(docs: list[Document], factors: dict[str, int] | None) -> list[Document]:
    """Répète les documents des petites sources (ex. {"xfund-fr": 10}) pour qu'elles pèsent plus."""
    if not factors:
        return docs
    out = []
    for d in docs:
        out.extend([d] * int(factors.get(d.source, 1)))
    return out


def load_docs(files: Iterable[str | Path], split: str, limit: int | None = None) -> list[Document]:
    docs = [d for f in files for d in read_jsonl(f) if d.split == split]
    return docs[:limit] if limit else docs


EXAM_LABELS = Path(__file__).resolve().parents[2] / "data" / "exam" / "plusFacteurs_labels.json"


def exam_fingerprints(path: Path = EXAM_LABELS) -> list[list[str]]:
    """Les 40 premiers mots de chaque page de l'examen (vide si le fichier n'existe pas)."""
    if not path.exists():
        return []
    return list(json.loads(path.read_text()).get("fingerprints", {}).values())


def is_exam_page(page, fingerprints: list[list[str]], threshold: float = 0.8) -> bool:
    head = Counter(w.text for w in page.words[:40])
    for fp in fingerprints:
        common = sum((head & Counter(fp)).values())
        if fp and common / len(fp) >= threshold:
            return True
    return False


def drop_exam_pages(docs: list[Document], fingerprints: list[list[str]] | None = None
                    ) -> tuple[list[Document], int]:
    """Retire les pages de l'examen des documents d'entraînement. L'examen ne doit JAMAIS être appris :
    sinon le modèle récite les étiquettes qu'on lui a données (ici : celles pré-remplies par un ancien
    modèle) et la note de l'examen ne mesure plus rien. Renvoie (documents, nombre de pages retirées)."""
    fps = exam_fingerprints() if fingerprints is None else fingerprints
    if not fps:
        return docs, 0
    out, removed = [], 0
    for d in docs:
        keep = [p for p in d.pages if not is_exam_page(p, fps)]
        removed += len(d.pages) - len(keep)
        if keep:
            d.pages = keep
            out.append(d)
    return out, removed
