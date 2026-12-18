"""Quadrilatères de texte : une ligne penchée (photo) n'est pas un rectangle droit.

Un quad = 4 points dans l'ordre haut-gauche, haut-droite, bas-droite, bas-gauche.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image

Point = tuple[float, float]
Quad = list[Point]


def box_quad(b) -> Quad:
    x0, y0, x1, y1 = b
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def quad_box(q: Quad) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in q], [p[1] for p in q]
    return min(xs), min(ys), max(xs), max(ys)


def _lerp(a: Point, b: Point, t: float) -> Point:
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def quad_height(q: Quad) -> float:
    return (math.dist(q[0], q[3]) + math.dist(q[1], q[2])) / 2


def quad_length(q: Quad) -> float:
    return (math.dist(q[0], q[1]) + math.dist(q[3], q[2])) / 2


def resize_quad(q: Quad, dx: float, dy: float) -> Quad:
    """Agrandit (dx, dy > 0) ou rétrécit (< 0) le quad le long de ses propres axes, en pixels."""
    tl, tr, br, bl = q
    h, length = max(quad_height(q), 1e-6), max(quad_length(q), 1e-6)
    ty, tx = -dy / h, -dx / length
    tl, bl = _lerp(tl, bl, ty), _lerp(bl, tl, ty)
    tr, br = _lerp(tr, br, ty), _lerp(br, tr, ty)
    tl, tr = _lerp(tl, tr, tx), _lerp(tr, tl, tx)
    bl, br = _lerp(bl, br, tx), _lerp(br, bl, tx)
    return [tl, tr, br, bl]


def sub_quad(q: Quad, f0: float, f1: float) -> Quad:
    """Morceau du quad entre les fractions f0 et f1 de sa longueur."""
    tl, tr, br, bl = q
    return [_lerp(tl, tr, f0), _lerp(tl, tr, f1), _lerp(bl, br, f1), _lerp(bl, br, f0)]


def rotate_points(pts, angle: float, cx: float, cy: float):
    """Tourne les points de -angle (radians) autour de (cx, cy) : redresse une page penchée de angle."""
    c, s = math.cos(-angle), math.sin(-angle)
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in pts]


def warp_quad(img: Image.Image, q: Quad, height: int) -> np.ndarray:
    """Quad -> image droite de `height` px de haut (largeur proportionnelle)."""
    w = max(8, int(round(quad_length(q) * height / max(quad_height(q), 1))))
    tl, tr, br, bl = q
    data = (*tl, *bl, *br, *tr)  # ordre PIL : haut-gauche, bas-gauche, bas-droite, haut-droite
    out = img.transform((w, height), Image.QUAD, data, resample=Image.BILINEAR, fillcolor=255)
    return np.asarray(out, dtype=np.uint8)
