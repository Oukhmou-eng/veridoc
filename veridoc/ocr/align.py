"""Étiquettes des mots lus par l'OCR, reprises des vrais mots de la facture générée (v16).

Les vrais mots (avec leur étiquette) sont déformés comme l'image ; chaque mot OCR prend l'étiquette du vrai
mot qu'il recouvre le plus. B-/I- : un mot OCR est B- seulement s'il est le premier mot OCR posé sur un vrai
mot du champ ; le reste du champ est I- (un vrai mot coupé en deux par l'OCR donne B- puis I-, la suite
d'une désignation sur la ligne d'après reste I-).
"""

from __future__ import annotations

import numpy as np

from veridoc.ocr.geometry import quad_box


def align_labels(ocr_quads, gold_quads, gold_labels, min_cover: float = 0.3) -> list[str]:
    if not ocr_quads:
        return []
    if not gold_quads:
        return ["O"] * len(ocr_quads)
    o = np.array([quad_box(q) for q in ocr_quads], dtype=np.float64)  # (N, 4)
    g = np.array([quad_box(q) for q in gold_quads], dtype=np.float64)  # (M, 4)
    w = np.clip(np.minimum(o[:, None, 2], g[None, :, 2]) - np.maximum(o[:, None, 0], g[None, :, 0]), 0, None)
    h = np.clip(np.minimum(o[:, None, 3], g[None, :, 3]) - np.maximum(o[:, None, 1], g[None, :, 1]), 0, None)
    inter = w * h
    o_area = np.maximum((o[:, 2] - o[:, 0]) * (o[:, 3] - o[:, 1]), 1e-6)
    g_area = np.maximum((g[:, 2] - g[:, 0]) * (g[:, 3] - g[:, 1]), 1e-6)
    cover = np.maximum(inter / o_area[:, None], inter / g_area[None, :])
    best = cover.argmax(1)
    # numéro de champ de chaque vrai mot : B-X en ouvre un ; I-X continue le dernier champ X ouvert, même
    # si d'autres champs sont entre les deux (suite d'une désignation sur la ligne d'après)
    span_of, last, cur = [], {}, -1
    for lab in gold_labels:
        if lab == "O":
            span_of.append(-1)
            continue
        f = lab[2:]
        if lab.startswith("B-") or f not in last:
            cur += 1
            last[f] = cur
        span_of.append(last[f])
    labels, seen_span = [], set()
    for i, j in enumerate(best.tolist()):
        lab = gold_labels[j] if cover[i, j] >= min_cover else "O"
        if lab == "O":
            labels.append("O")
            continue
        sp = span_of[j]
        # B- pour le premier mot lu de ce champ, I- ensuite (comme dans les vraies étiquettes : la suite d'une
        # désignation sur la ligne d'après reste I-, même si les prix de la ligne sont lus entre les deux)
        labels.append(("I-" if sp in seen_span else "B-") + lab[2:])
        seen_span.add(sp)
    return labels
