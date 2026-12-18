"""Ré-étiqueter un PDF généré dans l'ORDRE DE LECTURE DU PARSEUR.

Pourquoi : le générateur connaît l'étiquette de chaque mot qu'il écrit, mais dans l'ordre où il les écrit
(bloc fournisseur entier, puis bloc client…). Sur un vrai PDF, pdfplumber lit ligne par ligne : la 1re ligne
du fournisseur, puis la 1re ligne du client à droite, puis la 2e ligne du fournisseur… Si on entraîne sur
l'ordre du générateur, le modèle voit en production un ordre qu'il n'a jamais vu.

Solution : on relit le PDF généré avec le même parseur qu'en production (parse_pdf), et on transfère à chaque
mot lu l'étiquette du mot écrit qui se trouve au même endroit. Les B-/I- sont recalculés dans le nouvel
ordre :
un champ coupé par un autre texte (ex. désignation sur deux lignes, avec la quantité au milieu) devient deux
morceaux, exactement comme le modèle les verra plus tard.
"""

from __future__ import annotations

from dataclasses import dataclass

from veridoc.schema import Page, Word


@dataclass
class Written:
    text: str
    bbox: tuple[int, int, int, int]
    field: str | None
    inst: int  # numéro de l'occurrence du champ (une valeur = un numéro)


def transfer(written: list[Written], parsed: list[Word]) -> tuple[list[Word], int]:
    """Donne à chaque mot lu le champ du mot écrit dont le centre tombe dedans (même ligne).

    Renvoie (mots étiquetés, nombre de mots lus sans correspondance).
    """
    misses = 0
    fields: list[tuple[str | None, int]] = []
    for w in parsed:
        x0, y0, x1, y1 = w.bbox
        if x1 - x0 < 2:  # certains glyphes (€) ont une largeur nulle pour pdfplumber
            x1 = x0 + 8
        best, best_d = None, 1e9
        for cand in written:
            cx = (cand.bbox[0] + cand.bbox[2]) / 2
            cy = (cand.bbox[1] + cand.bbox[3]) / 2
            if x0 - 2 <= cx <= x1 + 2 and y0 - 6 <= cy <= y1 + 6:
                d = abs(cy - (y0 + y1) / 2) + (0 if w.text.startswith(cand.text) else 5)
                if d < best_d:
                    best, best_d = cand, d
        if best is None:
            misses += 1
            fields.append((None, -1))
        else:
            fields.append((best.field, best.inst))
    out, prev = [], (None, -1)
    for w, (field, inst) in zip(parsed, fields, strict=True):
        if field is None:
            label = "O"
        else:
            label = ("I-" if prev == (field, inst) else "B-") + field
        out.append(Word(text=w.text, bbox=w.bbox, label=label))
        prev = (field, inst) if field else (None, -1)
    return out, misses


def relabel_page(page: Page, written: list[Written], parsed_page: Page) -> int:
    page.words, misses = transfer(written, parsed_page.words)
    page.width, page.height = parsed_page.width, parsed_page.height
    return misses
