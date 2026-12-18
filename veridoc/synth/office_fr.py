"""Factures françaises synthétiques en Word (.docx) et Excel (.xlsx), avec leurs étiquettes.

Sert à mesurer la phase 3 : le modèle, entraîné sur des PDF, lit-il aussi bien Word et Excel une fois
convertis au format commun ? Les valeurs et libellés viennent des mêmes listes que le générateur PDF.

Les étiquettes « vraies » sont transférées aux mots lus par le parseur avec `transfer_labels` : on aligne
la suite de mots attendue avec la suite lue (difflib). Ça marche quel que soit le parseur (direct ou via
LibreOffice), même si l'ordre des mots change un peu.
"""

from __future__ import annotations

import difflib
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from faker import Faker

from veridoc.datasets.common import fields_from_labels
from veridoc.parsers.xlsx import cell_text
from veridoc.schema import Document
from veridoc.synth.invoice_fr import (
    DATE_LABELS,
    DESC_HEADS,
    DUE_LABELS,
    HT_LABELS,
    LINE_HEADS,
    NUM_LABELS,
    PRODUITS,
    QTY_HEADS,
    TITLES,
    TTC_LABELS,
    TVA_LABELS,
    TVA_RATES,
    UNIT_HEADS,
    fmt_amount,
    fmt_date,
)

Segment = tuple[str, str | None]  # (texte, champ) ; champ None = "O"


def sample_invoice(seed: int) -> dict:
    rng = random.Random(seed)
    fake = Faker("fr_FR")
    fake.seed_instance(seed)
    d = date(2022, 1, 1) + timedelta(days=rng.randrange(5 * 365))
    rate = rng.choice(TVA_RATES)
    items, subtotal = [], Decimal(0)
    for _ in range(rng.randint(1, 8)):
        qty = rng.choice([1, 1, 2, 3, 5, 10, 12])
        unit = Decimal(rng.randint(150, 250000)) / 100
        total = (unit * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal += total
        items.append((rng.choice(PRODUITS), qty, unit, total))
    tax = (subtotal * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "rng": rng,
        "vendor": fake.company(),
        "vendor_addr": [fake.street_address(), f"{fake.postcode()} {fake.city()}"],
        "siret": fake.siret(),
        "client": fake.company(),
        "client_addr": [fake.street_address(), f"{fake.postcode()} {fake.city()}"],
        "number": f"FA-{d.year}-{rng.randint(1, 9999):04d}",
        "date": d,
        "due": d + timedelta(days=rng.choice([0, 15, 30, 45])),
        "rate": rate,
        "items": items,
        "subtotal": subtotal,
        "tax": tax,
        "total": subtotal + tax,
        "labels": {k: rng.choice(v) for k, v in {
            "title": TITLES, "num": NUM_LABELS, "date": DATE_LABELS, "due": DUE_LABELS, "ht": HT_LABELS,
            "tva": TVA_LABELS, "ttc": TTC_LABELS, "desc": DESC_HEADS, "qty": QTY_HEADS, "unit": UNIT_HEADS,
            "line": LINE_HEADS}.items()},
    }


def gold_tokens(segments: list[Segment]) -> list[tuple[str, str]]:
    """Segments -> mots avec étiquettes BIO. Deux segments consécutifs du même champ = un seul champ."""
    out: list[tuple[str, str]] = []
    prev = None
    for text, field in segments:
        for i, tok in enumerate(text.split()):
            if field is None:
                out.append((tok, "O"))
            else:
                begin = i == 0 and prev != field
                out.append((tok, f"{'B' if begin else 'I'}-{field}"))
        prev = field if text.split() else prev
    return out


def transfer_labels(doc: Document, gold: list[tuple[str, str]]) -> Document:
    """Copie les étiquettes vraies sur les mots lus par un parseur, en alignant les deux suites de mots."""
    words = [w for p in doc.pages for w in p.words]
    sm = difflib.SequenceMatcher(a=[t for t, _ in gold], b=[w.text for w in words], autojunk=False)
    for w in words:
        w.label = "O"
    for block in sm.get_matching_blocks():
        for k in range(block.size):
            words[block.b + k].label = gold[block.a + k][1]
    for page in doc.pages:  # un I- devenu orphelin (mot voisin non aligné) redevient B-
        prev = "O"
        for w in page.words:
            if w.label.startswith("I-") and prev[2:] != w.label[2:]:
                w.label = "B-" + w.label[2:]
            prev = w.label
        doc.fields += fields_from_labels(page)
    return doc


def write_docx(inv: dict, path: str | Path) -> list[Segment]:
    from docx import Document as new_docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    lab, euro = inv["labels"], "€"
    segs: list[Segment] = []
    doc = new_docx()

    def para(parts: list[Segment], align=None, bold=False):
        p = doc.add_paragraph()
        for i, (text, field) in enumerate(parts):
            run = p.add_run(("" if i == 0 else " ") + text)
            run.bold = bold
            segs.append((text, field))
        if align:
            p.alignment = align

    para([(inv["vendor"], "VENDOR_NAME")], bold=True)
    for line in inv["vendor_addr"]:
        para([(line, "VENDOR_ADDRESS")])
    para([("SIRET :", None), (inv["siret"], None)])
    right = WD_ALIGN_PARAGRAPH.RIGHT
    para([("Facturé à :", None)], right)
    para([(inv["client"], "CUSTOMER_NAME")], right, bold=True)
    for line in inv["client_addr"]:
        para([(line, "CUSTOMER_ADDRESS")], right)
    para([(lab["title"], None)], bold=True)
    para([(lab["num"], None), (inv["number"], "INVOICE_NUMBER")])
    para([(lab["date"], None), (fmt_date(inv["date"], 0), "DATE")])
    para([(lab["due"], None), (fmt_date(inv["due"], 0), "DUE_DATE")])

    table = doc.add_table(rows=1, cols=4)
    for cell, head in zip(table.rows[0].cells, [lab["desc"], lab["qty"], f"{lab['unit']} ({euro})",
                                                f"{lab['line']} ({euro})"], strict=True):
        cell.text = head
        segs.append((head, None))
    for desc, qty, unit, total in inv["items"]:
        row = table.add_row().cells
        for cell, (text, field) in zip(row, [(desc, "ITEM_DESC"), (str(qty), "ITEM_QTY"),
                                             (fmt_amount(unit), "ITEM_UNIT_PRICE"),
                                             (fmt_amount(total), "ITEM_PRICE")], strict=True):
            cell.text = text
            segs.append((text, field))
    rate = f"{inv['rate']}".replace(".", ",")
    for label, amount, field in [(lab["ht"], inv["subtotal"], "SUBTOTAL"),
                                 (f"{lab['tva']} {rate} %", inv["tax"], "TAX"),
                                 (lab["ttc"], inv["total"], "TOTAL")]:
        para([(label, None), (fmt_amount(amount), field), (euro, "CURRENCY")], right)
    para([("Merci de votre confiance.", None)])
    doc.save(str(path))
    return segs


def write_xlsx(inv: dict, path: str | Path) -> list[Segment]:
    from openpyxl import Workbook

    lab = inv["labels"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Facture"
    for col, width in zip("ABCDE", [34, 6, 10, 16, 16], strict=True):
        ws.column_dimensions[col].width = width
    cells: dict[tuple[int, int], tuple[object, str | None]] = {}

    def put(row: int, col: int, value, field: str | None = None):
        ws.cell(row=row, column=col, value=value)
        cells[(row, col)] = (value, field)

    # blocs sur des lignes séparées : le parseur lit ligne par ligne, un champ sur deux lignes reste
    # ainsi un seul champ (rien d'autre n'est intercalé entre ses lignes)
    put(1, 1, inv["vendor"], "VENDOR_NAME")
    put(2, 1, inv["vendor_addr"][0], "VENDOR_ADDRESS")
    put(3, 1, inv["vendor_addr"][1], "VENDOR_ADDRESS")
    put(4, 1, f"SIRET : {inv['siret']}")
    put(6, 4, lab["num"])
    put(6, 5, inv["number"], "INVOICE_NUMBER")
    put(7, 4, lab["date"])
    put(7, 5, inv["date"], "DATE")  # vraie date Excel
    put(8, 4, lab["due"])
    put(8, 5, inv["due"], "DUE_DATE")
    put(10, 4, "Facturé à :")
    put(11, 4, inv["client"], "CUSTOMER_NAME")
    put(12, 4, inv["client_addr"][0], "CUSTOMER_ADDRESS")
    put(13, 4, inv["client_addr"][1], "CUSTOMER_ADDRESS")
    put(15, 1, lab["title"])
    for col, head in enumerate([lab["desc"], None, lab["qty"], lab["unit"], lab["line"]], start=1):
        if head:
            put(17, col, head)
    row = 18
    for desc, qty, unit, total in inv["items"]:
        put(row, 1, desc, "ITEM_DESC")
        put(row, 3, qty, "ITEM_QTY")
        put(row, 4, float(unit), "ITEM_UNIT_PRICE")  # vrais nombres Excel
        put(row, 5, float(total), "ITEM_PRICE")
        row += 1
    row += 1
    rate = f"{inv['rate']}".replace(".", ",")
    for label, amount, field in [(lab["ht"], inv["subtotal"], "SUBTOTAL"),
                                 (f"{lab['tva']} {rate} %", inv["tax"], "TAX"),
                                 (lab["ttc"], inv["total"], "TOTAL")]:
        put(row, 4, label)
        put(row, 5, float(amount), field)
        row += 1
    wb.save(str(path))
    # ordre de lecture du parseur : ligne par ligne, puis colonne par colonne
    segs: list[Segment] = []
    for key in sorted(cells):
        value, field = cells[key]
        segs.append((cell_text(value), field))
    return segs
