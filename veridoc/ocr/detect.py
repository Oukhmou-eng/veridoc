"""Carte de probabilité du détecteur -> boîtes de segments de texte (sans scipy ni OpenCV)."""

from __future__ import annotations

import numpy as np

from veridoc.ocr.data import SHRINK_X, SHRINK_Y
from veridoc.ocr.geometry import quad_box, quad_height, quad_length, resize_quad


def components(mask: np.ndarray) -> list[tuple[int, int, int, int, int]]:
    """Composantes 8-connexes d'un masque booléen, par plages de pixels ligne par ligne.

    Renvoie (x0, y0, x1, y1, aire) en pixels du masque, x1 / y1 exclus."""
    parent: list[int] = []

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    runs: list[tuple[int, int, int]] = []  # (y, x0, x1 exclu)
    prev: list[int] = []
    for y in range(mask.shape[0]):
        row = mask[y].astype(np.int8)
        d = np.diff(np.concatenate(([0], row, [0])))
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        cur = []
        j = 0
        for s, e in zip(starts.tolist(), ends.tolist(), strict=True):
            k = len(runs)
            runs.append((y, s, e))
            parent.append(k)
            cur.append(k)
            while j < len(prev) and runs[prev[j]][2] < s:  # plage précédente finie avant (8-connexe)
                j += 1
            jj = j
            while jj < len(prev) and runs[prev[jj]][1] <= e:
                ra, rb = find(k), find(prev[jj])
                if ra != rb:
                    parent[ra] = rb
                jj += 1
        prev = cur
    boxes: dict[int, list[int]] = {}
    for k, (y, s, e) in enumerate(runs):
        r = find(k)
        b = boxes.get(r)
        if b is None:
            boxes[r] = [s, y, e, y + 1, e - s]
        else:
            b[0], b[1], b[2], b[3] = min(b[0], s), min(b[1], y), max(b[2], e), max(b[3], y + 1)
            b[4] += e - s
    return [tuple(b) for b in boxes.values()]


def oriented_components(mask: np.ndarray, min_area: int = 2):
    """Composantes avec leur orientation (moments) -> (quad dans le masque, angle, longueur, épaisseur)."""
    runs, roots = _runs(mask)
    groups: dict[int, list[tuple[int, int, int]]] = {}
    for r, run in zip(roots, runs, strict=True):
        groups.setdefault(r, []).append(run)
    out = []
    for rs in groups.values():
        n = sx = sy = sxx = syy = sxy = 0.0
        for y, s, e in rs:
            k = e - s
            a = k * (s + e - 1) / 2  # somme des x
            q = ((e - 1) * e * (2 * e - 1) - (s - 1) * s * (2 * s - 1)) / 6  # somme des x²
            n += k
            sx += a
            sy += k * y
            sxx += q
            syy += k * y * y
            sxy += a * y
        if n < min_area:
            continue
        mx, my = sx / n, sy / n
        cxx, cyy, cxy = sxx / n - mx * mx, syy / n - my * my, sxy / n - mx * my
        ang = 0.5 * np.arctan2(2 * cxy, cxx - cyy)
        out.append([rs, float(ang)])
    # angle de la page : médiane des composantes longues ; les petites (un chiffre seul…) la prennent
    longs = [a for rs, a in out if _extent(rs, a)[0] > 4 * max(_extent(rs, a)[1], 1)]
    page = float(np.median(longs)) if longs else 0.0
    res = []
    for rs, ang in out:
        length, thick, *_ = _extent(rs, ang)
        if abs(ang - page) > np.radians(8) or length < 3 * max(thick, 1):
            ang = page
        length, thick, u0, u1, v0, v1 = _extent(rs, ang)
        c, s_ = np.cos(ang), np.sin(ang)
        pts = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        quad = [(u * c - v * s_, u * s_ + v * c) for u, v in pts]
        res.append((quad, ang, length, thick))
    return res, page


def _runs(mask: np.ndarray):
    parent: list[int] = []

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    runs: list[tuple[int, int, int]] = []
    prev: list[int] = []
    for y in range(mask.shape[0]):
        d = np.diff(np.concatenate(([0], mask[y].astype(np.int8), [0])))
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        cur = []
        j = 0
        for s, e in zip(starts.tolist(), ends.tolist(), strict=True):
            k = len(runs)
            runs.append((y, s, e))
            parent.append(k)
            cur.append(k)
            while j < len(prev) and runs[prev[j]][2] < s:
                j += 1
            jj = j
            while jj < len(prev) and runs[prev[jj]][1] <= e:
                ra, rb = find(k), find(prev[jj])
                if ra != rb:
                    parent[ra] = rb
                jj += 1
        prev = cur
    return runs, [find(k) for k in range(len(runs))]


def _extent(rs, ang: float):
    """Étendue des pixels le long de l'axe (u) et en travers (v). Coordonnées : centre des pixels ± 0,5."""
    c, s = np.cos(ang), np.sin(ang)
    a = np.array(rs, dtype=np.float64)  # (y, x0, x1 exclu)
    ys = np.concatenate([a[:, 0], a[:, 0]]) + 0.5
    xs = np.concatenate([a[:, 1], a[:, 2]])  # bords gauche / droit des plages
    u = xs * c + ys * s
    v = -xs * s + ys * c
    u0, u1 = u.min(), u.max()
    v0, v1 = v.min() - 0.5, v.max() + 0.5
    return u1 - u0, v1 - v0, u0, u1, v0, v1


# Les taches de la carte débordent d'environ un demi-pixel : les segments trouvés sont ~1,5 fois plus hauts
# que les vraies lignes. Le lecteur a appris avec ces découpes-là : on ne touche pas aux segments (EDGE = 0),
# on corrige seulement la hauteur des boîtes de mots (pipeline.WORD_H).
EDGE = 0.0  # pixels de la carte


def quads_from_map(prob: np.ndarray, thresh: float = 0.5, min_area: int = 2):
    """Carte (H/2, W/2) -> (quads dans l'image d'entrée, angle de la page en radians).

    Chaque quad est agrandi pour annuler le rétrécissement des cibles d'entraînement."""
    comps, page = oriented_components(prob > thresh, min_area)
    out = []
    for quad, _, length, thick in comps:
        if EDGE:
            quad = resize_quad(quad, -min(EDGE, (length - 1) / 2), -min(EDGE, (thick - 1) / 2))
        q = [(2 * x, 2 * y) for x, y in quad]  # carte -> image entière
        h = quad_height(q) / (1 - 2 * SHRINK_Y)
        out.append(resize_quad(q, SHRINK_X * h, SHRINK_Y * h))
    out = _grow_small(out)
    out.sort(key=lambda q: (quad_box(q)[1], quad_box(q)[0]))
    return out, page


def _grow_small(quads: list) -> list:
    """Un chiffre seul (« 3 » dans la colonne Qté, « 2 » de « 2 359,18 ») donne une tache trop petite : la
    découpe ne contient qu'un bout du chiffre et le lecteur lit n'importe quoi. On lui donne au moins la
    hauteur médiane des lignes de la page (v16.1)."""
    if len(quads) < 5:
        return quads
    med = float(np.median([quad_height(q) for q in quads]))
    out = []
    for q in quads:
        h, length = quad_height(q), quad_length(q)
        if h < 0.75 * med:
            q = resize_quad(q, max(0.0, (0.55 * med - length) / 2), (med - h) / 2)
        out.append(q)
    return out


def boxes_from_map(prob: np.ndarray, thresh: float = 0.5, min_area: int = 2) -> list[list[float]]:
    """Comme quads_from_map, en boîtes droites [x0, y0, x1, y1]."""
    return [list(quad_box(q)) for q in quads_from_map(prob, thresh, min_area)[0]]


def iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def match_boxes(pred, gold, thr: float = 0.5) -> int:
    """Nombre de boîtes prédites qui recouvrent une boîte vraie (chacune utilisée une fois)."""
    used = set()
    tp = 0
    for p in pred:
        best, bi = thr, -1
        for i, g in enumerate(gold):
            if i in used or g[1] > p[3] or g[3] < p[1]:
                continue
            v = iou(p, g)
            if v >= best:
                best, bi = v, i
        if bi >= 0:
            used.add(bi)
            tp += 1
    return tp
