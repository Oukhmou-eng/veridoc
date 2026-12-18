"""Images d'entraînement pour l'OCR : une facture générée (PDF + mots avec positions) devient une image
« scan » ou « photo », et on sait exactement où est chaque mot dans l'image.

- `render_pdf_page` : la page en niveaux de gris, à la résolution voulue (pypdfium2, déjà installé avec
  pdfplumber) ;
- `segments` : les mots regroupés en SEGMENTS = morceaux de ligne (mots séparés par une simple espace).
  Le détecteur trouve les segments, le lecteur lit un segment entier (espaces comprises), puis on recoupe
  en mots ;
- `augment` : défauts d'un vrai scan / d'une vraie photo (perspective, rotation, flou, bruit, ombre,
  JPEG, papier teinté, perte de résolution). Les boîtes suivent les mêmes transformations.
"""

from __future__ import annotations

import io
import random
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

from veridoc.ocr.geometry import Quad, box_quad, quad_box
from veridoc.schema import SCALE, Page


@dataclass
class Segment:
    text: str
    box: tuple[float, float, float, float]  # pixels (x0, y0, x1, y1)
    words: list[tuple[str, tuple[float, float, float, float]]]  # mots du segment avec leurs boîtes
    quad: Quad | None = None  # v14.1 : les 4 coins réels (ligne penchée sur une photo)

    def __post_init__(self) -> None:
        if self.quad is None:
            self.quad = box_quad(self.box)


def render_pdf_page(pdf_path: str, page_index: int, dpi: float) -> Image.Image:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        img = pdf[page_index].render(scale=dpi / 72.0).to_pil().convert("L")
    finally:
        pdf.close()
    return img


def segments(page: Page, img_w: int, img_h: int) -> list[Segment]:
    """Mots de la page (boîtes 0–1000) -> segments en pixels de l'image."""
    words = []
    for w in page.words:
        x0, y0, x1, y1 = w.bbox
        words.append(
            (w.text, (x0 * img_w / SCALE, y0 * img_h / SCALE, x1 * img_w / SCALE, y1 * img_h / SCALE))
        )
    words.sort(key=lambda t: ((t[1][1] + t[1][3]) / 2, t[1][0]))
    lines: list[list] = []
    for t, b in words:
        cy, h = (b[1] + b[3]) / 2, b[3] - b[1]
        for line in lines:
            lb = line[-1][1]
            if abs(cy - (lb[1] + lb[3]) / 2) < 0.45 * max(h, lb[3] - lb[1]):
                line.append((t, b))
                break
        else:
            lines.append([(t, b)])
    out: list[Segment] = []
    for line in lines:
        line.sort(key=lambda t: t[1][0])
        cur = [line[0]]
        for t, b in line[1:]:
            pb = cur[-1][1]
            h = max(b[3] - b[1], pb[3] - pb[1], 1.0)
            if b[0] - pb[2] > 0.9 * h or b[0] < pb[0]:
                out.append(_seg(cur))
                cur = [(t, b)]
            else:
                cur.append((t, b))
        out.append(_seg(cur))
    return out


def _seg(words) -> Segment:
    box = (
        min(b[0] for _, b in words),
        min(b[1] for _, b in words),
        max(b[2] for _, b in words),
        max(b[3] for _, b in words),
    )
    return Segment(" ".join(t for t, _ in words), box, list(words))


# ------------------------------------------------------------------------------ défauts scan / photo


def _coeffs(src: list[tuple[float, float]], dst: list[tuple[float, float]]) -> list[float]:
    """Coefficients PIL PERSPECTIVE qui envoient chaque point de dst sur le point de src."""
    a, b = [], []
    for (x, y), (u, v) in zip(dst, src, strict=True):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b += [u, v]
    return list(np.linalg.solve(np.array(a, dtype=float), np.array(b, dtype=float)))


def _apply(c: list[float], x: float, y: float) -> tuple[float, float]:
    d = c[6] * x + c[7] * y + 1
    return (c[0] * x + c[1] * y + c[2]) / d, (c[3] * x + c[4] * y + c[5]) / d


def augment(
    img: Image.Image, segs: list[Segment], rng: random.Random, mode: str = "scan"
) -> tuple[Image.Image, list[Segment]]:
    """Renvoie l'image abîmée et les segments déplacés (boîtes englobantes des coins transformés)."""
    w, h = img.size
    # 1) géométrie : rotation légère (scan) ou perspective + rotation (photo)
    angle = np.radians(rng.uniform(-1.2, 1.2) if mode == "scan" else rng.uniform(-6.0, 6.0))
    k = 0.0 if mode == "scan" else 0.035
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    cx, cy = w / 2, h / 2
    moved = []
    for x, y in corners:
        x += rng.uniform(-k, k) * w
        y += rng.uniform(-k, k) * h
        dx, dy = x - cx, y - cy
        moved.append(
            (cx + dx * np.cos(angle) - dy * np.sin(angle), cy + dx * np.sin(angle) + dy * np.cos(angle))
        )
    pad = int(0.06 * max(w, h)) if mode == "photo" else int(0.01 * max(w, h))
    out_w, out_h = w + 2 * pad, h + 2 * pad
    dst = [(x + pad, y + pad) for x, y in moved]
    inv = _coeffs(corners, dst)  # sortie -> entrée (pour PIL)
    fwd = _coeffs(dst, corners)  # entrée -> sortie (pour les boîtes)
    bg = rng.randint(200, 255) if mode == "scan" else rng.randint(60, 200)
    img = img.transform((out_w, out_h), Image.PERSPECTIVE, inv, resample=Image.BILINEAR, fillcolor=bg)

    def move(b):
        pts = [_apply(fwd, x, y) for x, y in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]))]
        return (
            min(p[0] for p in pts),
            min(p[1] for p in pts),
            max(p[0] for p in pts),
            max(p[1] for p in pts),
        )

    def move_q(q):
        return [_apply(fwd, x, y) for x, y in q]

    new = []
    for s in segs:
        q = move_q(s.quad)
        new.append(Segment(s.text, quad_box(q), [(t, move(b)) for t, b in s.words], q))

    # 2) photométrie
    a = np.asarray(img, dtype=np.float32)
    lo, hi = rng.uniform(0, 40), rng.uniform(200, 255)  # contraste / papier teinté
    a = lo + a * (hi - lo) / 255.0
    if mode == "photo" or rng.random() < 0.3:  # ombre / éclairage inégal
        gx = np.linspace(rng.uniform(-1, 1), rng.uniform(-1, 1), out_w)[None, :]
        gy = np.linspace(rng.uniform(-1, 1), rng.uniform(-1, 1), out_h)[:, None]
        a *= 1 - rng.uniform(0.05, 0.35 if mode == "photo" else 0.12) * (gx + gy + 2) / 4
    a += np.random.default_rng(rng.randint(0, 2**31)).normal(0, rng.uniform(2, 12), a.shape)
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    r = rng.uniform(0, 1.3 if mode == "photo" else 0.8)
    if r > 0.25:
        img = img.filter(ImageFilter.GaussianBlur(r))
    if rng.random() < 0.4:  # perte de résolution (photo de loin, fax)
        f = rng.uniform(0.6, 0.9)
        small = img.resize((int(out_w * f), int(out_h * f)), Image.BILINEAR)
        img = small.resize((out_w, out_h), Image.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=rng.randint(35, 92))
    img = Image.open(io.BytesIO(buf.getvalue())).convert("L")
    return img, new
