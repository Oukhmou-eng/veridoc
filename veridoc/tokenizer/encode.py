"""Transforme une page (mots + boîtes + étiquettes) en entrées pour le modèle.

Chaque mot est découpé en tokens ; chaque token hérite de la boîte de son mot.
L'étiquette n'est mise que sur le PREMIER token du mot ; les suivants reçoivent -100,
la valeur que PyTorch ignore dans la perte. Ainsi un mot compte une seule fois.

Une page trop longue (plus de max_length tokens) est découpée en fenêtres qui se
chevauchent de `stride` tokens, pour qu'aucun mot ne perde son contexte.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from tokenizers import Tokenizer

from veridoc.labels import LABEL2ID
from veridoc.schema import SCALE, Page

IGNORE = -100
CLS_BOX = (0, 0, 0, 0)
SEP_BOX = (SCALE, SCALE, SCALE, SCALE)


@dataclass
class Encoded:
    input_ids: list[int]
    bboxes: list[tuple[int, int, int, int]]
    labels: list[int]  # IGNORE sauf sur le premier token de chaque mot
    word_ids: list[int | None]  # index du mot dans page.words, None pour [CLS]/[SEP]
    attention_mask: list[int] = field(default_factory=list)


def load_tokenizer(path: str | Path) -> Tokenizer:
    return Tokenizer.from_file(str(path))


def encode_page(tok: Tokenizer, page: Page, max_length: int = 512, stride: int = 128) -> list[Encoded]:
    """Encode une page ; renvoie une ou plusieurs fenêtres de taille <= max_length."""
    if stride >= max_length - 2:
        raise ValueError("stride doit être plus petit que max_length - 2")
    cls_id, sep_id = tok.token_to_id("[CLS]"), tok.token_to_id("[SEP]")
    pad_id = tok.token_to_id("[PAD]")

    ids: list[int] = []
    boxes: list[tuple[int, int, int, int]] = []
    labels: list[int] = []
    word_ids: list[int] = []
    for i, word in enumerate(page.words):
        piece_ids = tok.encode(word.text, add_special_tokens=False).ids or [tok.token_to_id("[UNK]")]
        for j, pid in enumerate(piece_ids):
            ids.append(pid)
            boxes.append(word.bbox)
            labels.append(LABEL2ID.get(word.label, 0) if j == 0 else IGNORE)
            word_ids.append(i)

    body = max_length - 2
    windows: list[Encoded] = []
    start = 0
    while True:
        end = min(start + body, len(ids))
        win_ids = [cls_id, *ids[start:end], sep_id]
        enc = Encoded(
            input_ids=win_ids,
            bboxes=[CLS_BOX, *boxes[start:end], SEP_BOX],
            labels=[IGNORE, *labels[start:end], IGNORE],
            word_ids=[None, *word_ids[start:end], None],
            attention_mask=[1] * len(win_ids),
        )
        pad = max_length - len(win_ids)
        enc.input_ids += [pad_id] * pad
        enc.bboxes += [CLS_BOX] * pad
        enc.labels += [IGNORE] * pad
        enc.word_ids += [None] * pad
        enc.attention_mask += [0] * pad
        windows.append(enc)
        if end >= len(ids):
            break
        start = end - stride
    return windows
