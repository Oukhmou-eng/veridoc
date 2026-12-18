"""Remettre ensemble ce que la lecture ligne par ligne a coupé, puis regrouper les lignes d'articles.

pdfplumber lit ligne par ligne. Une désignation sur deux lignes, avec la quantité et les prix au milieu, sort
donc en deux morceaux (« Étude et modélisation numérique (Plan » … « d'expériences DoE) »). Pareil pour une
adresse à côté d'un autre bloc. Ici :
1. merge_multiline : deux morceaux du même champ, l'un juste sous l'autre (même colonne), sont fusionnés ;
2. group_items : chaque ligne d'article = un ITEM_PRICE + la désignation, la quantité et le prix unitaire
   de la même rangée.
Pas d'apprentissage ici : des règles simples de géométrie, faciles à vérifier.
"""

from __future__ import annotations

from dataclasses import replace

MULTILINE = {"ITEM_DESC", "VENDOR_ADDRESS", "CUSTOMER_ADDRESS", "VENDOR_NAME", "CUSTOMER_NAME"}


def _height(f) -> float:
    return max(f.bbox[3] - f.bbox[1], 1)


def merge_multiline(fields: list) -> list:
    """Fusionne les morceaux d'un même champ placés l'un sous l'autre (ligne suivante, même colonne)."""
    out: list = []
    # début de rangée d'articles : un montant ou une quantité sur la MÊME ligne que le morceau.
    anchors = [
        (f.page, (f.bbox[1] + f.bbox[3]) / 2)
        for f in fields
        if f.name in ("ITEM_PRICE", "ITEM_QTY", "ITEM_UNIT_PRICE")
    ]
    # hauteur d'une ligne de texte sur la page = le champ le moins haut (un montant, une date…)
    page_line_h: dict[int, float] = {}
    for f in fields:
        page_line_h[f.page] = min(page_line_h.get(f.page, 1e9), _height(f))
    for f in sorted(fields, key=lambda f: (f.page, f.bbox[1], f.bbox[0])):
        target = None
        fy, fh = (f.bbox[1] + f.bbox[3]) / 2, min(_height(f), 2 * page_line_h[f.page])
        new_row = f.name == "ITEM_DESC" and any(
            p == f.page and abs(cy - fy) <= 0.25 * fh for p, cy in anchors
        )
        if f.name in MULTILINE and not new_row:
            for g in reversed(out):
                if g.name != f.name or g.page != f.page:
                    continue
                line_h = page_line_h[f.page]
                gap = f.bbox[1] - g.bbox[3]
                # même colonne : les deux morceaux se recouvrent horizontalement (gauche, centré ou droite)
                same_column = min(f.bbox[2], g.bbox[2]) - max(f.bbox[0], g.bbox[0]) > 0
                if f.name == "ITEM_DESC" and f.bbox[0] > g.bbox[0] + 1.5 * line_h:
                    same_column = (
                        False  # une suite de désignation repart au bord gauche, pas après « Phase 2 : »
                    )
                if -0.3 * line_h <= gap <= 0.9 * line_h and same_column:
                    target = g
                break  # on ne regarde que le dernier morceau du même champ
        if target is None:
            out.append(f)
            continue
        i = out.index(target)
        out[i] = replace(
            target,
            text=f"{target.text} {f.text}",
            value=f"{target.value} {f.value}" if target.value and f.value else target.value or f.value,
            confidence=min(target.confidence, f.confidence),
            bbox=(
                min(target.bbox[0], f.bbox[0]),
                min(target.bbox[1], f.bbox[1]),
                max(target.bbox[2], f.bbox[2]),
                max(target.bbox[3], f.bbox[3]),
            ),
            word_ids=target.word_ids + f.word_ids,
        )
    return out


def group_items(fields: list) -> list[dict]:
    """Une entrée par ITEM_PRICE : {desc, qty, unit_price, price, confidence, page}."""
    items = []
    prices = [f for f in fields if f.name == "ITEM_PRICE"]
    others = [f for f in fields if f.name in ("ITEM_DESC", "ITEM_QTY", "ITEM_UNIT_PRICE")]
    for p in prices:
        cy = (p.bbox[1] + p.bbox[3]) / 2
        row = {"page": p.page, "price": p.value or p.text, "desc": None, "qty": None, "unit_price": None}
        confs = [p.confidence]
        for name, key in (("ITEM_DESC", "desc"), ("ITEM_QTY", "qty"), ("ITEM_UNIT_PRICE", "unit_price")):
            cands = [f for f in others if f.name == name and f.page == p.page]
            # le morceau dont la zone verticale contient le centre du prix, sinon le plus proche verticalement
            best = min(
                cands,
                default=None,
                key=lambda f: (
                    0
                    if f.bbox[1] - 3 <= cy <= f.bbox[3] + 3
                    else min(abs(cy - f.bbox[1]), abs(cy - f.bbox[3]))
                ),
            )
            # désignation : peut faire plusieurs lignes ; quantité / prix unitaire : sur la même rangée
            # seulement (sinon une quantité non trouvée était prise à la rangée voisine, v15.3)
            tol = 4 * _height(p) + _height(best) / 2 if best is not None and key == "desc" else None
            if best is not None and tol is None:
                tol = 0.8 * max(_height(p), _height(best))
            if best is not None and abs(cy - (best.bbox[1] + best.bbox[3]) / 2) < tol:
                row[key] = best.text if key == "desc" else (best.value or best.text)
                confs.append(best.confidence)
        row["confidence"] = round(min(confs), 4)
        _fill_qty(row)
        items.append(row)
    return items


def _num(v) -> float | None:
    try:
        return float(str(v).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def _fill_qty(row: dict) -> None:
    """Quantité manquante (chiffre seul pas trouvé) : Total / PU s'il tombe juste sur un entier. Marquée
    « calculée » pour que l'utilisateur sache qu'elle ne vient pas du document (v15.3)."""
    if row["qty"] is not None:
        return
    pu, total = _num(row["unit_price"]), _num(row["price"])
    if not pu or total is None or pu <= 0:
        return
    q = total / pu
    if 1 <= round(q) <= 100_000 and abs(q - round(q)) * pu < 0.015:
        row["qty"] = f"{round(q)} (calculée)"
