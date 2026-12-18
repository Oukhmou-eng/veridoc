"""OCR complet : image (photo, scan) ou PDF scanné -> Document (mots + positions + confiance).

1. le détecteur trouve les segments de texte (morceaux de ligne) ;
2. ordre de lecture : lignes de haut en bas, puis de gauche à droite ;
3. le lecteur (CRNN) lit chaque segment ; les positions des caractères dans la sortie CTC donnent la
   boîte de chaque mot ; la confiance d'un mot = la plus faible confiance de ses caractères.

Les poids sont cherchés dans runs/ocr_det/best.pt et runs/ocr_rec/best.pt (ou VERIDOC_OCR_DIR).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps

from veridoc.ocr.charset import CHARS
from veridoc.ocr.data import det_input
from veridoc.ocr.detect import quads_from_map
from veridoc.ocr.geometry import (
    quad_box,
    quad_height,
    quad_length,
    resize_quad,
    rotate_points,
    sub_quad,
    warp_quad,
)
from veridoc.ocr.models import REC_HEIGHT, Detector, Recognizer
from veridoc.schema import Document, Page, Word, normalize_bbox

ROOT = Path(__file__).resolve().parents[2]
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")
_MODELS: dict = {}
# hauteur des boîtes de mots / hauteur du segment détecté. Les segments détectés sont 1,49 fois plus hauts
# que les vraies lignes (médiane sur 606 segments de factures générées) -> 0,67 ; 0,75 donne le meilleur
# examen (propre / scan / photo : 105 / 111 / 105 contre 104 / 104 / 101 sans correction), v15.2
WORD_H = 0.75


def _weights_dir() -> Path:
    return Path(os.environ.get("VERIDOC_OCR_DIR", ROOT / "runs"))


def load_models(det: str | Path | None = None, rec: str | Path | None = None, device: str | None = None):
    key = (str(det), str(rec), device)
    if key in _MODELS:
        return _MODELS[key]
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    det = Path(det) if det else _weights_dir() / "ocr_det" / "best.pt"
    rec = Path(rec) if rec else _weights_dir() / "ocr_rec" / "best.pt"
    for p in (det, rec):
        if not p.exists():
            raise FileNotFoundError(f"Poids OCR introuvables : {p} (entraîne d'abord train_det / train_rec).")
    d, r = Detector(), Recognizer()
    d.load_state_dict(torch.load(det, map_location="cpu")["model"])
    r.load_state_dict(torch.load(rec, map_location="cpu")["model"])
    _MODELS[key] = (d.to(dev).eval(), r.to(dev).eval(), dev)
    return _MODELS[key]


# --- 1. détection ---


@torch.no_grad()
def detect(img: Image.Image, det: Detector, dev: torch.device, thresh: float = 0.5):
    """-> (quads en pixels de l'image, angle de la page en radians)."""
    a, k = det_input(img)
    x = torch.from_numpy(a.astype(np.float32) / 255.0)[None, None].to(dev)
    with torch.autocast(dev.type, dtype=torch.float16, enabled=dev.type == "cuda"):
        prob = torch.sigmoid(det(x).float())[0, 0].cpu().numpy()
    quads, angle = quads_from_map(prob, thresh)
    out = []
    for q in quads:
        q = [(x / k, y / k) for x, y in q]
        if quad_height(q) >= 4 and quad_length(q) >= 2:
            out.append(q)
    return out, angle


# --- 2. ordre de lecture ---


def reading_order(boxes: list[list[float]]) -> list[list[int]]:
    """Range les segments (boîtes de la page redressée) en lignes, chaque ligne de gauche à droite.
    Renvoie les indices des boîtes."""
    lines: list[list[int]] = []
    for i in sorted(range(len(boxes)), key=lambda i: (boxes[i][1] + boxes[i][3]) / 2):
        b = boxes[i]
        cy, h = (b[1] + b[3]) / 2, b[3] - b[1]
        if lines:
            last = [boxes[j] for j in lines[-1]]
            lcy = sum((s[1] + s[3]) / 2 for s in last) / len(last)
            lh = sum(s[3] - s[1] for s in last) / len(last)
            if abs(cy - lcy) < 0.45 * min(h, lh):
                lines[-1].append(i)
                continue
        lines.append([i])
    return [sorted(line, key=lambda i: boxes[i][0]) for line in lines]


# --- 3. lecture ---


def crop(img: Image.Image, quad) -> tuple[np.ndarray, list]:
    """Comme crop_segment (marges moyennes), sans limite de largeur. Renvoie (pixels, quad agrandi)."""
    h = quad_height(quad)
    q = resize_quad(quad, 0.2 * h, 0.09 * h)
    return warp_quad(img, q, REC_HEIGHT), q


def ink_runs(a: np.ndarray, gap: int = 3) -> list[tuple[int, int]]:
    """Colonnes d'encre du crop (32 px de haut) -> plages [x0, x1) ; deux plages séparées de moins de `gap`
    colonnes blanches sont réunies (lettres d'un même mot)."""
    lo, hi = float(a.min()), float(np.percentile(a, 90))
    if hi - lo < 30:
        return []
    ink = (a < (lo + hi) / 2).sum(0) > 0
    runs: list[list[int]] = []
    for x, v in enumerate(ink.tolist()):
        if v:
            if runs and x - runs[-1][1] <= gap:
                runs[-1][1] = x + 1
            else:
                runs.append([x, x + 1])
    return [(r0, r1) for r0, r1 in runs]


def word_extents(runs, frames: list[tuple[int, int]], w: int) -> list[tuple[float, float]]:
    """Bords de chaque mot dans le crop, à partir des plages d'encre (v16.2). Avant, seules les trames CTC
    donnaient la position : leur pic peut tomber quelques pixels avant l'encre, et un chiffre seul en début
    de ligne tombait dans la marge, avec une boîte de 1 px (le « 3 » de « 3 190,00 » restait O à
    l'étiquetage). Chaque plage va au mot dont le centre des trames est le plus proche ; une plage qui
    contient plusieurs centres (mots collés) est coupée à mi-chemin."""
    if not frames:
        return []
    cs = [4 * (t0 + t1) / 2 + 2 for t0, t1 in frames]
    lim = [
        (
            0.0 if k == 0 else (cs[k - 1] + cs[k]) / 2,
            float(w) if k == len(cs) - 1 else (cs[k] + cs[k + 1]) / 2,
        )
        for k in range(len(cs))
    ]
    ext: list[list[float] | None] = [None] * len(cs)
    for r0, r1 in runs:
        inside = [k for k, c in enumerate(cs) if r0 <= c < r1]
        if not inside:
            m = (r0 + r1) / 2
            k = min(range(len(cs)), key=lambda k: abs(cs[k] - m))
            if abs(cs[k] - m) > 16 + (r1 - r0) / 2:  # trait de tableau, tache loin de tout mot
                continue
            inside = [k]
        for k in inside:
            a = max(r0, lim[k][0]) if len(inside) > 1 else r0
            b = min(r1, lim[k][1]) if len(inside) > 1 else r1
            e = ext[k]
            ext[k] = [a, b] if e is None else [min(e[0], a), max(e[1], b)]
    out = []
    for (t0, t1), e in zip(frames, ext, strict=True):
        out.append(
            (float(e[0]), float(e[1])) if e else (float(max(0, 4 * t0 - 2)), float(min(w, 4 * t1 + 6)))
        )
    return out


def ctc_words(probs: np.ndarray) -> list[tuple[str, int, int, float]]:
    """Sortie (T, C) en probabilités -> mots (texte, 1re trame, dernière trame, confiance)."""
    best = probs.argmax(1)
    conf = probs.max(1)
    words, cur, t0, t1, cmin = [], "", 0, 0, 1.0
    prev = 0
    for t, c in enumerate(best.tolist()):
        if c != 0 and c != prev:
            ch = CHARS[c - 1]
            if ch == " ":
                if cur:
                    words.append((cur, t0, t1, cmin))
                cur, cmin = "", 1.0
            else:
                if not cur:
                    t0 = t
                cur += ch
                t1 = t
                cmin = min(cmin, float(conf[t]))
        prev = c
    if cur:
        words.append((cur, t0, t1, cmin))
    return words


@torch.no_grad()
def read_segments(img: Image.Image, quads, rec: Recognizer, dev: torch.device, batch: int = 32):
    """Chaque segment -> liste de (texte, quad du mot en pixels de l'image, confiance)."""
    crops = [crop(img, q) for q in quads]
    order = sorted(range(len(crops)), key=lambda i: crops[i][0].shape[1])
    out: list[list[tuple[str, list, float]]] = [[] for _ in quads]
    for k in range(0, len(order), batch):
        idx = order[k : k + batch]
        W = max(crops[i][0].shape[1] for i in idx)
        xs = torch.ones(len(idx), 1, REC_HEIGHT, W)
        for j, i in enumerate(idx):
            a = crops[i][0]
            xs[j, 0, :, : a.shape[1]] = torch.from_numpy(a.astype(np.float32) / 255.0)
        with torch.autocast(dev.type, dtype=torch.float16, enabled=dev.type == "cuda"):
            probs = rec(xs.to(dev)).float().softmax(-1).cpu().numpy()
        for j, i in enumerate(idx):
            a, q = crops[i]
            w = a.shape[1]
            T = (w + 3) // 4
            # positions dans le crop (quad agrandi) -> fractions du quad détecté, SANS les marges : la boîte
            # d'un mot a la hauteur de la ligne, comme les boîtes des mots d'un PDF (v15.1)
            L = max(quad_length(quads[i]), 1)
            M = (quad_length(q) - L) / 2
            runs = ink_runs(a)
            cw = ctc_words(probs[j, :T])
            ext = word_extents(runs, [(t0, t1) for _, t0, t1, _ in cw], w)
            for (text, _, _, c), (x0, x1) in zip(cw, ext, strict=True):
                g0 = (x0 / w * quad_length(q) - M) / L
                g1 = (x1 / w * quad_length(q) - M) / L
                g0, g1 = min(max(g0, 0.0), 1.0), min(max(g1, 0.0), 1.0)
                g1 = max(g1, min(1.0, g0 + 1 / L))
                wq = sub_quad(quads[i], g0, g1)
                wq = resize_quad(wq, 0.0, -(1 - WORD_H) / 2 * quad_height(wq))
                out[i].append((text, wq, c))
    return out


def drop_nested(quads: list, angle: float = 0.0, cx: float = 0.0, cy: float = 0.0) -> list:
    """Retire un segment presque entièrement couvert par un autre plus grand (deux taches pour le même
    texte, ex. un chiffre collé à un trait de tableau) : sinon le texte est lu deux fois (« 2 » et « 2| »)."""
    boxes = [quad_box(rotate_points(q, angle, cx, cy)) for q in quads]  # page redressée
    area = [max((b[2] - b[0]) * (b[3] - b[1]), 1e-6) for b in boxes]
    keep = []
    for i, a in enumerate(boxes):
        nested = False
        for j, b in enumerate(boxes):
            if i == j or area[j] < area[i] or (area[j] == area[i] and j > i):
                continue
            w = min(a[2], b[2]) - max(a[0], b[0])
            h = min(a[3], b[3]) - max(a[1], b[1])
            if w > 0 and h > 0 and w * h / area[i] > 0.6:
                nested = True
                break
        if not nested:
            keep.append(quads[i])
    return keep


_BORDERS = "|[]"


def strip_borders(text: str) -> str:
    """Trait vertical de tableau collé à un nombre ou un symbole monétaire (« 12| », « 3[ », « €| »)."""
    t = text
    while t and t[-1] in _BORDERS and any(ch.isdigit() or ch in "€$%" for ch in t[:-1]):
        t = t[:-1]
    while t and t[0] in _BORDERS and any(ch.isdigit() or ch in "€$%" for ch in t[1:]):
        t = t[1:]
    return "" if t and all(ch in _BORDERS for ch in t) else t


def is_noise(text: str, conf: float) -> bool:
    """Trait, cadre ou trame lus comme du texte : « omemeeeeeeee… », « 22222. », « −−–=»==~- »."""
    if conf < 0.2:
        return True
    if len(text) >= 2 and all(ch in "-−–—=~_»«|.·•*" for ch in text):
        return True
    if len(text) >= 5 and len(set(text)) <= 2 and not re.fullmatch(r"\d+([.,]\d+)*", text):
        return True  # pointillés lus comme des « 2 » ou des tirets
    letters = [ch for ch in text if ch.isalpha()]
    return len(text) >= 8 and len(letters) >= 0.8 * len(text) and len(set(text.lower())) <= 3


def ocr_words(img: Image.Image, models=None):
    """-> (mots [(texte, quad en pixels de l'image, confiance)] dans l'ordre de lecture, angle de la page).
    L'image doit être en niveaux de gris et déjà tournée selon l'EXIF."""
    det, rec, dev = models or load_models()
    quads, angle = detect(img, det, dev)
    W, H = img.size
    quads = drop_nested(quads, angle, W / 2, H / 2)
    boxes = [quad_box(rotate_points(q, angle, W / 2, H / 2)) for q in quads]
    order = [i for line in reading_order(boxes) for i in line]
    out = []
    for seg in read_segments(img, [quads[i] for i in order], rec, dev):
        for text, q, c in seg:
            text = strip_borders(text)
            if text and not is_noise(text, c):
                out.append((text, q, c))
    return out, angle


def words_to_page(words, angle: float, W: int, H: int, page_number: int = 1) -> Page:
    """Positions données dans la page REDRESSÉE (angle de la photo retiré), lignes horizontales comme
    dans un PDF."""
    page = Page(number=page_number, width=W, height=H)
    for text, q, c in words:
        x0, y0, x1, y1 = quad_box(rotate_points(q, angle, W / 2, H / 2))
        page.words.append(Word(text, normalize_bbox(x0, y0, x1, y1, W, H), confidence=round(c, 3)))
    return page


def ocr_image(img: Image.Image, page_number: int = 1, models=None) -> Page:
    img = ImageOps.exif_transpose(img).convert("L")
    words, angle = ocr_words(img, models)
    return words_to_page(words, angle, *img.size, page_number)


def ocr_file(path: str | Path, dpi: int = 200, models=None) -> Document:
    """Image ou PDF (chaque page rendue en image puis lue)."""
    path = Path(path)
    doc = Document(id=path.stem, source="user", split="test")
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        from veridoc.ocr.render import render_pdf_page

        n = len(pdfium.PdfDocument(str(path)))
        for i in range(n):
            doc.pages.append(ocr_image(render_pdf_page(str(path), i, dpi), i + 1, models))
    else:
        im = Image.open(path)
        for i, frame in enumerate(_frames(im)):
            doc.pages.append(ocr_image(frame, i + 1, models))
    return doc


def _frames(im: Image.Image):
    """Toutes les pages d'un TIFF multipage, sinon l'image seule."""
    n = getattr(im, "n_frames", 1)
    for i in range(n):
        im.seek(i)
        yield im.copy()
