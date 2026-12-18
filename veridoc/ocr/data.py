"""Données d'entraînement de l'OCR, préparées une fois par scripts/make_ocr_data.py.

- lecteur : chaque segment découpé dans l'image abîmée, ramené à 32 px de haut, rangé dans des gros
  fichiers .npz (pas des centaines de milliers de petites images) ;
- détecteur : la page réduite (côté long 1024 px) en JPEG + les boîtes des segments en JSON ; la carte
  cible (boîtes rétrécies) est dessinée à la volée.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw
from torch.utils.data import Dataset

from veridoc.ocr.charset import encode
from veridoc.ocr.geometry import box_quad, quad_height, quad_length, resize_quad, warp_quad
from veridoc.ocr.models import REC_HEIGHT

MAX_REC_W = 1024
DET_SIDE = 1024
SHRINK_Y, SHRINK_X = 0.22, 0.12  # part de la hauteur retirée en haut / bas et à gauche / droite


def crop_segment(img: Image.Image, quad, rng: random.Random | None = None) -> np.ndarray | None:
    """Découpe un segment (quad, ou boîte x0 y0 x1 y1) avec une petite marge, redressé à 32 px de haut.

    None si trop long / plat."""
    q = box_quad(quad) if len(quad) == 4 and not isinstance(quad[0], (tuple, list)) else list(quad)
    h = quad_height(q)
    if h < 4 or quad_length(q) < 2:
        return None
    m = (lambda a, b: rng.uniform(a, b)) if rng else (lambda a, b: (a + b) / 2)
    q = resize_quad(q, m(0.05, 0.35) * h, m(0.0, 0.18) * h)
    if quad_length(q) * REC_HEIGHT / max(quad_height(q), 1) > MAX_REC_W:
        return None
    return warp_quad(img, q, REC_HEIGHT)


class RecDataset(Dataset):
    """Segments découpés (shards .npz) -> (image 1x32xW, cibles CTC)."""

    def __init__(self, files: list[str | Path], augment: bool = False, limit: int | None = None):
        self.items: list[tuple[np.ndarray, str]] = []
        for f in files:
            z = np.load(f, allow_pickle=False)
            data = np.load(str(f)[:-4] + ".npy", mmap_mode="r")  # pixels lus à la demande (peu de RAM)
            widths, texts = z["widths"], [str(t) for t in z["texts"]]
            off = 0
            for w, t in zip(widths, texts, strict=True):
                self.items.append((data[off : off + REC_HEIGHT * w].reshape(REC_HEIGHT, w), t))
                off += REC_HEIGHT * w
        if limit:
            self.items = self.items[:limit]
        self.augment = augment

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int):
        a, text = self.items[i]
        if self.augment:
            w = a.shape[1]
            k = random.uniform(0.85, 1.15)  # écriture plus serrée / plus large
            nw = int(min(MAX_REC_W, max(8, w * k)))
            a = np.asarray(Image.fromarray(a).resize((nw, REC_HEIGHT), Image.BILINEAR))
        x = torch.from_numpy(np.asarray(a, dtype=np.float32) / 255.0)[None]
        return x, torch.tensor(encode(text), dtype=torch.long), text


def rec_collate(batch):
    """Images complétées à droite (blanc) à la même largeur ; cibles concaténées pour la CTC."""
    width = max(x.shape[-1] for x, _, _ in batch)
    width = (width + 3) // 4 * 4
    xs = torch.ones(len(batch), 1, 32, width)
    for k, (x, _, _) in enumerate(batch):
        xs[k, :, :, : x.shape[-1]] = x
    targets = torch.cat([t for _, t, _ in batch])
    t_len = torch.tensor([len(t) for _, t, _ in batch])
    x_len = torch.tensor([(x.shape[-1] + 3) // 4 for x, _, _ in batch])
    return xs, targets, x_len, t_len, [s for _, _, s in batch]


def det_target(shapes, w: int, h: int) -> np.ndarray:
    """Carte cible à la moitié de la résolution : 1 dans chaque segment rétréci (quads ou boîtes)."""
    canvas = Image.new("L", (w // 2, h // 2), 0)
    draw = ImageDraw.Draw(canvas)
    for s in shapes:
        q = box_quad(s) if not isinstance(s[0], (tuple, list)) else [tuple(p) for p in s]
        bh = quad_height(q)
        q = resize_quad(q, -SHRINK_X * bh, -SHRINK_Y * bh)
        if quad_height(q) < 2 or quad_length(q) < 2:  # trop petit : on garde au moins un trait
            cx = sum(p[0] for p in q) / 4
            cy = sum(p[1] for p in q) / 4
            q = [(cx - 1, cy - 1), (cx + 1, cy - 1), (cx + 1, cy + 1), (cx - 1, cy + 1)]
        draw.polygon([(x / 2, y / 2) for x, y in q], fill=1)
    return np.asarray(canvas, dtype=np.float32)


def det_input(img: Image.Image, side: int = DET_SIDE) -> tuple[np.ndarray, float]:
    """Page -> tableau (H, W) côté long `side`, H et W multiples de 32 (complété en blanc) ; échelle."""
    k = side / max(img.size)
    w, h = int(round(img.width * k)), int(round(img.height * k))
    small = np.asarray(img.convert("L").resize((w, h), Image.BILINEAR), dtype=np.uint8)
    H, W = (h + 31) // 32 * 32, (w + 31) // 32 * 32
    out = np.full((H, W), 255, dtype=np.uint8)
    out[:h, :w] = small
    return out, k


class DetDataset(Dataset):
    def __init__(self, folder: str | Path, augment: bool = False):
        self.items = sorted(Path(folder).glob("*.json"))
        self.augment = augment

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int):
        meta = json.loads(self.items[i].read_text())
        img = Image.open(self.items[i].with_suffix(".jpg")).convert("L")
        a = np.asarray(img, dtype=np.uint8)
        boxes = meta.get("quads") or meta["boxes"]
        if self.augment and random.random() < 0.3:
            a = 255 - a  # pages / bandeaux en couleur inversée
        x = torch.from_numpy(a.astype(np.float32) / 255.0)[None]
        y = torch.from_numpy(det_target(boxes, a.shape[1], a.shape[0]))[None]
        return x, y


def det_collate(batch):
    H = max(x.shape[1] for x, _ in batch)
    W = max(x.shape[2] for x, _ in batch)
    xs = torch.ones(len(batch), 1, H, W)
    ys = torch.zeros(len(batch), 1, H // 2, W // 2)
    for k, (x, y) in enumerate(batch):
        xs[k, :, : x.shape[1], : x.shape[2]] = x
        ys[k, :, : y.shape[1], : y.shape[2]] = y
    return xs, ys
