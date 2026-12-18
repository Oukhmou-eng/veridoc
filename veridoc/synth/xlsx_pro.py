"""Factures Excel (.xlsx) réalistes et variées, étiquetées cellule par cellule (v11).

Un vrai fichier Excel de facture ressemble rarement au tableau simple du générateur v8 : titre fusionné sur
plusieurs colonnes, fournisseur à gauche ou à droite, bloc client à côté, numéro / date en petit tableau,
montants avec formats (« 1 234,50 MAD », « 20 % »), formules (=C18*D18, =SUM(…)), désignations sur deux
lignes, colonnes Réf. / Unité / Remise / TVA, ligne « Arrêtée la présente facture… », pied de page légal,
parfois une deuxième feuille (conditions générales).

Les étiquettes sont posées par CELLULE pendant l'écriture, puis copiées sur les mots que relit
`parsers/xlsx.py` : le modèle apprend sur exactement ce qu'il verra à l'utilisation.
Conventions : CURRENCY seulement à côté du TOTAL ; ITEM_QTY = le nombre seul ; TVA = montant.
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from faker import Faker
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from veridoc.datasets.common import fields_from_labels
from veridoc.parsers.xlsx import parse_xlsx
from veridoc.schema import Document
from veridoc.synth.invoice_pro import (
    FOURNITURES,
    PRESTATIONS,
    UNITES,
    digits,
    en_lettres,
    ma_address,
    ma_company,
    tagline,
)

AMOUNT_FIELDS = {"SUBTOTAL", "TAX", "TOTAL", "ITEM_PRICE", "ITEM_UNIT_PRICE"}
NUMERIC = re.compile(r"^[-−(]?[\d.,  ]+\)?%?$")
ACCENTS = ["1F3A5F", "0B5345", "7B241C", "2C2C2C", "4A235A", "1B4F72", "8A5A00", "123C69"]


MISSIONS = [
    "Modèle de prévision des ventes",
    "Pipeline d'ingestion et qualité des données",
    "Ateliers de cadrage avec la direction",
    "Audit de sécurité du système d'information",
    "Paramétrage de l'ERP (module achats)",
    "Formation des utilisateurs clés",
    "Développement de tableaux de bord Power BI",
    "Assistance à maîtrise d'ouvrage",
    "Recette fonctionnelle et corrections",
    "Rédaction des spécifications détaillées",
]
OUVRAGES = [
    "Démolition de cloisons y compris évacuation des gravats",
    "Béton armé pour semelles et longrines",
    "Maçonnerie en agglos de 15 cm",
    "Enduit au mortier de ciment sur murs",
    "Zellige fait main posé au mortier de chaux",
    "Tadelakt sur murs de salle d'eau",
    "Plinthes en marbre de Taza",
    "Étanchéité multicouche de la terrasse",
    "Fourniture et pose de faux plafond en plâtre",
    "Peinture glycéro sur menuiseries",
]
PRODUITS_PHARMA = [
    "Paracétamol 500 mg B/20",
    "Sérum physiologique 5 ml x 40",
    "Thermomètre électronique flexible",
    "Gants d'examen latex taille M (x100)",
    "Compresses stériles 10x10 (x50)",
    "Vitamine C 1000 mg effervescent B/20",
    "Masques chirurgicaux type IIR (x50)",
]
LOTS = [
    "LOT 1 : GROS ŒUVRE",
    "LOT 2 : REVÊTEMENTS",
    "LOT 3 : ÉTANCHÉITÉ",
    "LOT 4 : PEINTURE",
    "Phase 1 : Étude",
    "Phase 2 : Réalisation",
    "Phase 3 : Mise en service",
    "MATÉRIEL",
    "PRESTATIONS",
]


def q2(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Put:
    field: str | None = None  # étiquette de toute la cellule
    segs: list[tuple[str, str | None]] | None = None  # ou : morceaux (texte, champ) dans la cellule
    inst: int = 0


@dataclass
class Sheet:
    """Écrit les cellules et retient leur étiquette."""

    ws: object
    rng: random.Random
    labels: dict[str, Put] = field(default_factory=dict)
    n_inst: int = 0
    base: float = 11  # taille de police par défaut de la feuille (export comptable : 8–9)

    def new_inst(self) -> int:
        self.n_inst += 1
        return self.n_inst

    def put(
        self,
        r: int,
        c: int,
        value,
        fld: str | None = None,
        *,
        fmt: str | None = None,
        bold=False,
        size: float | None = None,
        align: str | None = None,
        wrap=False,
        to_col: int | None = None,
        color: str | None = None,
        fill: str | None = None,
        inst: int | None = None,
        segs: list[tuple[str, str | None]] | None = None,
        italic=False,
    ):
        cell = self.ws.cell(row=r, column=c, value=value)
        if fmt:
            cell.number_format = fmt
        if bold or size or color or italic or self.base != 11:
            cell.font = Font(bold=bold, size=size or self.base, color=color, italic=italic)
        if align or wrap:
            cell.alignment = Alignment(horizontal=align, vertical="top" if wrap else None, wrap_text=wrap)
        if fill:
            cell.fill = PatternFill("solid", fgColor=fill)
        if to_col and to_col > c:
            self.ws.merge_cells(start_row=r, start_column=c, end_row=r, end_column=to_col)
        self.labels[cell.coordinate] = Put(fld, segs, self.new_inst() if inst is None else inst)
        return cell


@dataclass
class Item:
    desc: str
    ref: str
    unit: str
    qty: Decimal
    price: Decimal
    disc: Decimal  # remise en %

    @property
    def total(self) -> Decimal:
        return q2(self.qty * self.price * (1 - self.disc / 100))


def _money_fmt(rng: random.Random, cur: str) -> tuple[str, bool]:
    """Format des montants ; bool = la devise est dans le format."""
    k = rng.random()
    if k < 0.45:
        return "#,##0.00", False
    if k < 0.6:
        return "0.00", False
    if k < 0.85:
        return f'#,##0.00 "{cur}"' if cur != "€" else "#,##0.00 €", True
    return f"#,##0.00\\ [${cur}-40C]" if cur == "€" else f'#,##0.00\\ "{cur}"', True


def generate_xlsx_invoice(seed: int, out_dir: str | Path, keep: bool = True) -> Document:
    rng = random.Random(seed)
    fake = Faker("fr_FR")
    fake.seed_instance(seed)
    ma = rng.random() < 0.65
    cur = rng.choice(["MAD", "MAD", "DH", "Dhs"]) if ma else rng.choice(["€", "€", "EUR"])
    rate = (
        rng.choice([Decimal(20)] * 5 + [Decimal(14), Decimal(10)])
        if ma
        else rng.choice([Decimal(20)] * 5 + [Decimal(10), Decimal("5.5")])
    )

    def company() -> str:
        if ma:
            return ma_company(rng)
        n = fake.company()
        return n if rng.random() < 0.5 else f"{n} {rng.choice(['SARL', 'SAS', 'SA', 'EURL'])}"

    def address() -> list[str]:
        if ma:
            return ma_address(rng)
        return [fake.street_address(), f"{fake.postcode()} {fake.city()}"]

    def ids() -> list[str]:
        if ma:
            out = [f"ICE : {digits(rng, 15)}"]
            if rng.random() < 0.5:
                out.append(f"RC : {rng.randint(10000, 699999)}  IF : {digits(rng, 8)}")
            return out
        return [f"SIRET : {fake.siret()}"] + ([f"TVA : FR{digits(rng, 11)}"] if rng.random() < 0.5 else [])

    vendor, v_addr, v_ids = company(), address(), ids()
    client = (
        company()
        if rng.random() < 0.8
        else (f"{rng.choice(['M.', 'Mme', 'Monsieur', 'Madame'])} {fake.last_name()}")
    )
    c_addr, c_ids = address(), ids() if rng.random() < 0.6 else []
    d = date(2022, 1, 1) + timedelta(days=rng.randrange(5 * 365))
    due = d + timedelta(days=rng.choice([0, 15, 30, 30, 45, 60])) if rng.random() < 0.75 else None
    num = rng.choice(["FA-{y}-{n:04d}", "F{y}{n:05d}", "{n:03d}/{y}", "FAC{yy}-{n:03d}", "N{n:06d}"]).format(
        y=d.year, yy=str(d.year)[2:], n=rng.randint(1, 9999)
    )

    cols_kind = rng.randrange(8)
    pool = PRESTATIONS if rng.random() < 0.5 else FOURNITURES
    if cols_kind == 5:
        pool = MISSIONS
    elif cols_kind == 7:
        pool = OUVRAGES
    elif rng.random() < 0.1:
        pool = PRODUITS_PHARMA
    with_disc = rng.random() < 0.2
    items = []
    for _ in range(rng.randint(1, 10)):
        unit = rng.choice(UNITES)
        qty = (
            Decimal(rng.choice([1, 1, 1, 2, 3, 4, 5, 10, 12, 20, 50]))
            if rng.random() < 0.85
            else Decimal(rng.randint(5, 500)) / 4
        )
        price = Decimal(rng.randint(500, 3_000_000 if pool is PRESTATIONS else 400_000)) / 100
        disc = Decimal(rng.choice([0, 0, 5, 10, 15])) if with_disc else Decimal(0)
        ref = f"{rng.choice(['ART', 'REF', 'P', 'S'])}-{digits(rng, 4)}"
        items.append(Item(rng.choice(pool), ref, unit, qty, price, disc))
    subtotal = sum((it.total for it in items), Decimal(0))
    tax = q2(subtotal * rate / 100)
    total = subtotal + tax

    # --------------------------------------------------------------- mise en page (gabarit)
    lay = {
        "margin": rng.random() < 0.5,  # colonne A étroite et vide
        "header": rng.choice([0, 0, 1, 1, 2, 2, 3, 3, 4, 5]),  # 0 fournisseur gauche + titre droite,
        # 1 titre centré, 2 fournisseur à droite, 3 bandeau coloré, 4 fiche libellé / valeur (client
        # compris), 5 export comptable « clé : valeur »
        "meta": rng.randrange(3),  # 0 libellé / valeur, 1 petit tableau horizontal, 2 dans une phrase
        "client": rng.randrange(3),  # 0 à droite, 1 à gauche sous le fournisseur, 2 sur une ligne
        "cols": cols_kind,  # jeu de colonnes du tableau
        "ship": rng.random() < 0.2,  # bloc « Livrer à » (adresse de livraison : O)
        "lots": cols_kind == 7 or rng.random() < 0.1,  # titres de lots + sous-totaux de lot (O)
        "small": rng.random() < 0.2,
        "totals": rng.randrange(2),  # 0 sous la dernière colonne, 1 avec devise dans une case à part
        "formulas": rng.random() < 0.5,
    }
    template = hashlib.sha1(repr(sorted(lay.items())).encode()).hexdigest()[:8]
    split = "test" if int(template, 16) % 100 < 20 else "train"

    col_sets = [
        ["desc", "qty", "price", "total"],
        ["ref", "desc", "qty", "price", "total"],
        ["desc", "unit", "qty", "price", "total"],
        ["ref", "desc", "unit", "qty", "price", "vat", "total"],
        ["qty", "desc", "price", "total"],  # modèle bureautique : quantité en premier
        ["who", "desc", "qty", "price", "total"],  # temps passé : intervenant, heures, taux horaire
        ["ref", "desc", "qty", "price", "vat", "total", "ttc"],  # export : TTC par ligne (O)
        ["num", "desc", "unit", "qty", "price", "total"],  # travaux : n° de poste, lots
    ]
    cols = list(col_sets[lay["cols"]])
    if with_disc:
        cols.insert(cols.index("total"), "disc")
    base = 2 if lay["margin"] else 1
    widths = {
        "ref": rng.uniform(9, 13),
        "desc": rng.uniform(28, 48),
        "unit": rng.uniform(6, 9),
        "qty": rng.uniform(6, 10),
        "price": rng.uniform(12, 16),
        "disc": rng.uniform(7, 10),
        "vat": rng.uniform(6, 9),
        "total": rng.uniform(13, 17),
        "who": rng.uniform(22, 32),
        "num": rng.uniform(5, 7),
        "ttc": rng.uniform(12, 15),
    }
    col = {name: base + i for i, name in enumerate(cols)}
    last = base + len(cols) - 1
    first = base

    wb = Workbook()
    ws = wb.active
    ws.title = rng.choice(["Facture", "Feuil1", "FACTURE", f"Facture {num}".replace("/", "-")[:30], "Sheet1"])
    if lay["margin"]:
        ws.column_dimensions["A"].width = rng.uniform(1.5, 4)
    for name, c in col.items():
        ws.column_dimensions[get_column_letter(c)].width = widths[name]
    sh = Sheet(ws, rng, base=rng.choice([8, 9]) if lay["small"] else 11)
    accent = rng.choice(ACCENTS)
    money, cur_in_fmt = _money_fmt(rng, cur)
    title = rng.choice(
        ["FACTURE", "Facture", "FACTURE N°", "FACTURE PROFORMA", "NOTE D'HONORAIRES"]
        if rng.random() < 0.3
        else ["FACTURE", "Facture"]
    )

    def vendor_block(r: int, c: int, align=None, big=True, to_col=None) -> int:
        sh.put(
            r,
            c,
            vendor,
            "VENDOR_NAME",
            bold=True,
            size=rng.choice([12, 14, 16, 18]) if big else 11,
            align=align,
            color=accent if rng.random() < 0.5 else None,
            to_col=to_col,
        )
        r += 1
        if big and rng.random() < 0.35:
            sh.put(r, c, tagline(rng), None, italic=True, size=9, align=align, to_col=to_col)
            r += 1
        inst = sh.new_inst()
        for line in v_addr:
            sh.put(r, c, line, "VENDOR_ADDRESS", inst=inst, align=align, to_col=to_col)
            r += 1
        if rng.random() < 0.6:
            tel = (
                f"Tél : +212 5 {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)}"
                if ma
                else f"Tél : {fake.phone_number()}"
            )
            sh.put(r, c, tel, None, size=9, align=align, to_col=to_col)
            r += 1
        return r

    def client_block(r: int, c: int, to_col=None) -> int:
        sh.put(
            r,
            c,
            rng.choice(["Client :", "Facturé à :", "FACTURER À", "Destinataire", "Doit :"]),
            None,
            bold=True,
            to_col=to_col,
        )
        r += 1
        sh.put(r, c, client, "CUSTOMER_NAME", bold=rng.random() < 0.5, to_col=to_col)
        r += 1
        inst = sh.new_inst()
        for line in c_addr:
            sh.put(r, c, line, "CUSTOMER_ADDRESS", inst=inst, to_col=to_col)
            r += 1
        for line in c_ids[: rng.randint(0, len(c_ids))]:
            sh.put(r, c, line, None, size=9, to_col=to_col)
            r += 1
        return r

    date_fmt = rng.choice(["dd/mm/yyyy", "dd/mm/yyyy", "d mmmm yyyy", "dd-mm-yyyy", None])

    def date_value(x: date):
        return x if date_fmt else x.strftime("%d/%m/%Y")  # parfois une date écrite comme du texte

    meta_rows = [
        (rng.choice(["N° facture", "Facture N°", "Numéro", "N°"]), num, "INVOICE_NUMBER"),
        (rng.choice(["Date", "Date facture", "Date d'émission", "Le"]), date_value(d), "DATE"),
    ]
    if due:
        meta_rows.append(
            (rng.choice(["Échéance", "Date d'échéance", "À régler avant le"]), date_value(due), "DUE_DATE")
        )
    if rng.random() < 0.4:
        meta_rows.append(
            (
                rng.choice(["Réf. client", "Code client", "Bon de commande"]),
                f"{rng.choice(['CL', 'BC', 'C'])}-{digits(rng, 5)}",
                None,
            )
        )

    def meta_block(r: int, c_lab: int, c_val: int) -> int:
        if lay["meta"] == 1 and c_val - c_lab < 1:
            lay["meta"] = 0
        if lay["meta"] == 0:
            for lab, val, fld in meta_rows:
                sh.put(
                    r,
                    c_lab,
                    lab + rng.choice([" :", "", " :"]),
                    None,
                    bold=rng.random() < 0.5,
                    align="right" if rng.random() < 0.3 else None,
                )
                sh.put(
                    r,
                    c_val,
                    val,
                    fld,
                    fmt=date_fmt if isinstance(val, date) else None,
                    align=rng.choice([None, "left", "right"]),
                )
                r += 1
        elif lay["meta"] == 1:  # petit tableau : libellés en ligne, valeurs dessous
            cc = c_lab
            for lab, val, fld in meta_rows[: c_val - c_lab + 1]:
                sh.put(r, cc, lab, None, bold=True, fill="EEEEEE", align="center")
                sh.put(r + 1, cc, val, fld, fmt=date_fmt if isinstance(val, date) else None, align="center")
                cc += 1
            r += 2
        else:  # « Facture N° FA-2026-0012 du 12/03/2026 »
            ds = d.strftime("%d/%m/%Y")
            segs = [
                (rng.choice(["Facture N°", "FACTURE N°", "Facture n°"]), None),
                (num, "INVOICE_NUMBER"),
                ("du", None),
                (ds, "DATE"),
            ]
            sh.put(r, c_lab, " ".join(t for t, _ in segs), None, bold=True, segs=segs, size=12)
            r += 1
            if due:
                segs = [
                    (rng.choice(["Échéance :", "À payer avant le"]), None),
                    (due.strftime("%d/%m/%Y"), "DUE_DATE"),
                ]
                sh.put(r, c_lab, " ".join(t for t, _ in segs), None, segs=segs)
                r += 1
        return r

    # --------------------------------------------------------------- en-tête
    mid = col.get("qty", first + 2)
    r = 1 + rng.randint(0, 2)
    h = lay["header"]
    if h == 0:
        sh.put(
            r,
            last - 1,
            title,
            None,
            bold=True,
            size=rng.choice([16, 18, 20, 22]),
            align="right",
            to_col=last,
            color=accent,
        )
        rv = vendor_block(r, first)
        rm = meta_block(r + 2, last - 1, last)
        r = max(rv, rm) + 1
    elif h == 1:
        sh.put(r, first, title, None, bold=True, size=rng.choice([16, 18, 20]), align="center", to_col=last)
        r += 2
        rv = vendor_block(r, first, big=rng.random() < 0.5)
        rm = meta_block(r, last - 1, last)
        r = max(rv, rm) + 1
    elif h == 2:
        rv = vendor_block(r, last - 1, align="right", to_col=last)
        sh.put(r, first, title, None, bold=True, size=rng.choice([16, 20]), color=accent)
        rm = meta_block(r + 2, first, first + 1)
        r = max(rv, rm) + 1
    elif h == 4:  # fiche : tableau libellé / valeur à gauche, client compris ; émetteur à droite
        sh.put(
            r, first, vendor, "VENDOR_NAME", bold=True, size=16, to_col=first + 1 if first + 1 < mid else None
        )
        sh.put(r, last - 1, title, None, bold=True, size=18, align="right", to_col=last)
        r += 1
        if rng.random() < 0.5:
            sh.put(r, first, tagline(rng), None, italic=True, size=9)
        r += 2
        rows = [(lab, val, fld) for lab, val, fld in meta_rows]
        rows.insert(
            rng.randint(1, len(rows)),
            (rng.choice(["Client", "Client :", "Facturé à"]), client, "CUSTOMER_NAME"),
        )
        idx = [x[2] for x in rows].index("CUSTOMER_NAME")
        rows.insert(
            idx + 1,
            (rng.choice(["Adresse client", "Adresse", "Adresse :"]), ", ".join(c_addr), "CUSTOMER_ADDRESS"),
        )
        if rng.random() < 0.5:
            rows.append(("Période", f"du 01/{d:%m/%Y} au {d:%d/%m/%Y}", None))
        r0 = r
        for lab, val, fld in rows:
            sh.put(r, first, lab, None, bold=True, fill=rng.choice(["F2F2F2", None]))
            wrap = fld == "CUSTOMER_ADDRESS" and rng.random() < 0.5
            if wrap:
                ws.row_dimensions[r].height = 30
            sh.put(
                r,
                first + 1,
                val,
                fld,
                fmt=date_fmt if isinstance(val, date) else None,
                align="left",
                wrap=wrap,
            )
            r += 1
        rr = r0
        sh.put(rr, last - 1, rng.choice(["Émetteur :", "Fournisseur :", "De :"]), None, bold=True)
        rr += 1
        inst = sh.new_inst()
        for line in v_addr:
            sh.put(rr, last - 1, line, "VENDOR_ADDRESS", inst=inst, to_col=last)
            rr += 1
        sh.put(rr, last - 1, v_ids[0], None, to_col=last)
        r = max(r, rr + 1) + 1
    elif h == 5:  # export comptable : lignes « clé : valeur » à gauche et à droite
        left = [
            [("Société :", None), (vendor, "VENDOR_NAME")],
            [("Adresse :", None), (", ".join(v_addr), "VENDOR_ADDRESS")],
            [(f"Tiers : C{digits(rng, 5)} -", None), (client, "CUSTOMER_NAME")],
            [
                (rng.choice(["Adr. tiers :", "Adresse tiers :"]), None),
                (", ".join(c_addr), "CUSTOMER_ADDRESS"),
            ],
        ]
        right = [
            [("Document : FACTURE", None), (num, "INVOICE_NUMBER")],
            [(rng.choice(["Date pièce :", "Date :"]), None), (d.strftime("%d/%m/%Y"), "DATE")],
        ]
        if due:
            right.append([("Échéance :", None), (due.strftime("%d/%m/%Y"), "DUE_DATE")])
        split_col = max(mid, first + 1)
        for i in range(max(len(left), len(right))):
            if i < len(left):
                segs = left[i]
                sh.put(
                    r + i, first, " ".join(t for t, _ in segs), None, segs=segs, to_col=split_col, bold=i == 0
                )
            if i < len(right) and split_col + 1 <= last:
                segs = right[i]
                sh.put(r + i, split_col + 1, " ".join(t for t, _ in segs), None, segs=segs, to_col=last)
        r += max(len(left), len(right)) + 1
    else:
        ws.row_dimensions[r].height = rng.uniform(26, 36)
        sh.put(r, first, vendor, "VENDOR_NAME", bold=True, size=16, color="FFFFFF", fill=accent, to_col=mid)
        sh.put(
            r,
            mid + 1,
            title,
            None,
            bold=True,
            size=16,
            color="FFFFFF",
            fill=accent,
            align="right",
            to_col=last,
        )
        r += 1
        if rng.random() < 0.4:
            sh.put(r, first, tagline(rng), None, italic=True, size=9)
            r += 1
        sh.put(r, first, ", ".join(v_addr), "VENDOR_ADDRESS")
        r += 2
        r = meta_block(r, last - 1, last) + 1

    # --------------------------------------------------------------- client
    def ship_block(r: int, c: int, to_col=None) -> int:
        sh.put(
            r,
            c,
            rng.choice(["Livrer à :", "EXPÉDIER À", "Adresse de livraison", "Lieu d'intervention :"]),
            None,
            bold=True,
            to_col=to_col,
        )
        r += 1
        sh.put(
            r,
            c,
            f"{rng.choice(['M.', 'Mme'])} {fake.last_name()} — "
            f"{rng.choice(['réception', 'service technique', 'magasin'])}",
            None,
            to_col=to_col,
        )
        r += 1
        for line in address():
            sh.put(r, c, line, None, to_col=to_col)
            r += 1
        return r

    if h in (4, 5):
        pass  # le client est déjà dans l'en-tête
    elif lay["client"] == 0:
        rc = client_block(r, max(mid, last - 2), to_col=last if rng.random() < 0.5 else None)
        rs = ship_block(r, first) if lay["ship"] else r
        r = max(rc, rs) + 1
    elif lay["client"] == 1:
        rc = client_block(r, first, to_col=first + 1 if lay["ship"] and first + 1 < mid else None)
        rs = ship_block(r, max(mid, last - 2), to_col=last) if lay["ship"] else r
        r = max(rc, rs) + 1
    else:
        segs = [
            (rng.choice(["Client :", "Facturé à :"]), None),
            (client, "CUSTOMER_NAME"),
            ("—", None),
            (", ".join(c_addr), "CUSTOMER_ADDRESS"),
        ]
        sh.put(r, first, " ".join(t for t, _ in segs), None, segs=segs)
        r += 2
    if rng.random() < 0.3:
        sh.put(
            r,
            first,
            f"Objet : {rng.choice(['Travaux', 'Fourniture de matériel', 'Prestations'])} "
            f"{rng.choice(['- ' + fake.city(), 'selon devis n° ' + digits(rng, 4), ''])}".strip(),
            None,
        )
        r += 2

    # --------------------------------------------------------------- tableau
    heads = {
        "ref": ["Réf.", "Code", "Référence"],
        "desc": ["Désignation", "Description", "Libellé", "Article", "Désignation des travaux"],
        "unit": ["Unité", "U", "Unité"],
        "qty": ["Qté", "Quantité", "Qté"],
        "price": ["P.U. HT", "Prix unitaire", "PU HT", "Prix U. HT"],
        "disc": ["Remise", "Rem. %"],
        "vat": ["TVA", "TVA %"],
        "total": ["Montant HT", "Total HT", "Montant", "Total"],
        "who": ["Consultant", "Intervenant", "Technicien"],
        "num": ["N°", "Poste", "Art."],
        "ttc": ["Montant TTC", "Total TTC"],
    }
    if "who" in col:
        heads["qty"] = ["Heures", "Jours", "Nb heures"]
        heads["price"] = ["Taux horaire", "Tarif jour", "Taux HT"]
    thin = Side(style="thin", color="999999")
    head_fill = rng.choice([accent, "DDDDDD", None])
    for name, c in col.items():
        cell = sh.put(
            r,
            c,
            rng.choice(heads[name]),
            None,
            bold=True,
            align="center",
            color="FFFFFF" if head_fill == accent else None,
            fill=head_fill,
        )
        cell.border = Border(bottom=thin, top=thin)
    r += 1
    first_item = r
    wrap_desc = rng.random() < 0.4
    item_rows: list[int] = []
    lot_breaks: dict[int, str] = {}
    if lay["lots"] and len(items) >= 2:
        n_lots = min(len(items), rng.randint(2, 3))
        cuts = sorted(rng.sample(range(1, len(items)), n_lots - 1)) if len(items) > 1 else []
        names = rng.sample(LOTS, n_lots)
        lot_breaks = {0: names[0], **{c: names[i + 1] for i, c in enumerate(cuts)}}
    people = [
        f"{rng.choice(['Salma', 'Youssef', 'Nadia', 'Karim', 'Julie', 'Thomas'])} {fake.last_name()} "
        f"({rng.choice(['Data Scientist', 'Chef de projet', 'Développeur', 'Consultant senior'])})"
        for _ in range(3)
    ]
    lot_start = None

    def close_lot(r: int, lot_start: int) -> int:
        tcol = col["total"]
        sh.put(
            r,
            first,
            f"Sous-total {lot_name.split(':')[0].strip().lower()}",
            None,
            align="right",
            to_col=tcol - 1,
            italic=True,
        )
        sh.put(
            r,
            tcol,
            f"=SUM({get_column_letter(tcol)}{lot_start}:{get_column_letter(tcol)}{r - 1})"
            if lay["formulas"]
            else float(sum((items[k].total for k in lot_idx), Decimal(0))),
            None,
            fmt=money,
        )
        return r + 1

    lot_name, lot_idx = "", []
    for k, it in enumerate(items):
        if k in lot_breaks:
            if lot_start is not None:
                r = close_lot(r, lot_start)
            lot_name, lot_idx = lot_breaks[k], []
            sh.put(r, first, lot_name, None, bold=True, to_col=last)
            r += 1
            lot_start = r
        lot_idx.append(k)
        item_rows.append(r)
        if wrap_desc:
            n_lines = max(1, -(-len(it.desc) // max(int(widths["desc"]) - 1, 1)))
            ws.row_dimensions[r].height = 15 * n_lines
        for name, c in col.items():
            L = get_column_letter
            if name == "desc":
                sh.put(r, c, it.desc, "ITEM_DESC", wrap=wrap_desc)
            elif name == "ref":
                sh.put(r, c, it.ref, None)
            elif name == "num":
                sh.put(
                    r,
                    c,
                    f"{max(1, len([b for b in lot_breaks if b <= k]))}.{len(lot_idx)}",
                    None,
                    align="center",
                )
            elif name == "who":
                sh.put(r, c, rng.choice(people), None)
            elif name == "ttc":
                if lay["formulas"]:
                    sh.put(r, c, f"={L(col['total'])}{r}*{1 + float(rate) / 100}", None, fmt=money)
                else:
                    sh.put(r, c, float(q2(it.total * (1 + rate / 100))), None, fmt=money)
            elif name == "unit":
                sh.put(r, c, it.unit, None, align="center")
            elif name == "qty":
                q = int(it.qty) if it.qty == int(it.qty) else float(it.qty)
                sh.put(
                    r,
                    c,
                    q,
                    "ITEM_QTY",
                    fmt="General" if isinstance(q, int) else "0.00",
                    align=rng.choice([None, "center"]),
                )
            elif name == "price":
                sh.put(r, c, float(it.price), "ITEM_UNIT_PRICE", fmt=money)
            elif name == "disc":
                sh.put(r, c, float(it.disc) / 100 if it.disc else None, None, fmt="0%")
            elif name == "vat":
                sh.put(r, c, float(rate) / 100, None, fmt=rng.choice(["0%", "0.0%"]), align="center")
            else:
                if lay["formulas"]:
                    f = f"={L(col['qty'])}{r}*{L(col['price'])}{r}"
                    if "disc" in col:
                        f += f"*(1-{L(col['disc'])}{r})"
                    if rng.random() < 0.3:
                        f = f"=ROUND({f[1:]},2)"
                    sh.put(r, c, f, "ITEM_PRICE", fmt=money)
                else:
                    sh.put(r, c, float(it.total), "ITEM_PRICE", fmt=money)
        r += 1
    if lot_start is not None:
        r = close_lot(r, lot_start)
    if rng.random() < 0.4:
        r += rng.randint(1, 4)  # lignes vides du modèle de facture
    last_item = r - 1
    r += 1

    # --------------------------------------------------------------- totaux
    tc = col["total"]
    lc = tc - 1 if tc - 1 > first else tc - 1
    L = get_column_letter
    tot_rows = [
        ("ht", rng.choice(["Total HT", "TOTAL HT", "Montant HT", "Sous-total"]), subtotal, "SUBTOTAL"),
        (
            "tva",
            rng.choice([f"TVA {rate:g} %", f"TVA ({rate:g}%)", "TVA", "Montant TVA"]).replace(".", ","),
            tax,
            "TAX",
        ),
        (
            "ttc",
            rng.choice(["Total TTC", "TOTAL TTC", "Net à payer", "NET À PAYER TTC", "Montant TTC"]),
            total,
            "TOTAL",
        ),
    ]
    rows_at = {}
    sep_cur = lay["totals"] == 1 and not cur_in_fmt
    for key, lab, amount, fld in tot_rows:
        sh.put(r, lc, lab, None, bold=key == "ttc", align="right" if rng.random() < 0.6 else None)
        if lay["formulas"]:
            if key == "ht":
                f = (
                    f"=SUM({L(tc)}{first_item}:{L(tc)}{last_item})"
                    if not lot_breaks
                    else "=" + "+".join(f"{L(tc)}{x}" for x in item_rows)
                )
            elif key == "tva":
                f = rng.choice(
                    [
                        f"={L(tc)}{rows_at['ht']}*{rate / 100}",
                        f"={L(tc)}{rows_at['ht']}*{rate}%",
                        f"=ROUND({L(tc)}{rows_at['ht']}*{rate / 100},2)",
                    ]
                )
            else:
                f = f"={L(tc)}{rows_at['ht']}+{L(tc)}{rows_at['tva']}"
            sh.put(r, tc, f, fld, fmt=money, bold=key == "ttc")
        else:
            sh.put(r, tc, float(amount), fld, fmt=money, bold=key == "ttc")
        if sep_cur:
            ws.column_dimensions[L(tc + 1)].width = 6
            sh.put(r, tc + 1, cur, "CURRENCY" if key == "ttc" else None)
        rows_at[key] = r
        r += 1
    if rng.random() < 0.15:
        dep = q2(total * Decimal("0.3"))
        sh.put(r, lc, rng.choice(["Acompte versé", "Avance reçue"]), None, align="right")
        sh.put(r, tc, float(-dep), None, fmt=money)
        r += 1
        sh.put(r, lc, "Reste à payer", None, bold=True, align="right")
        sh.put(r, tc, float(total - dep), None, fmt=money, bold=True)
        r += 1
    r += 1
    if ma and rng.random() < 0.5:
        unit_name = "dirhams" if cur != "€" else "euros"
        ent, cts = int(total), int((total - int(total)) * 100)
        words = f"{en_lettres(ent)} {unit_name}" + (f" et {en_lettres(cts)} centimes" if cts else "")
        sh.put(r, first, f"Arrêtée la présente facture à la somme de : {words} TTC.", None, italic=True)
        r += 2
    if rng.random() < 0.6:
        sh.put(
            r,
            first,
            rng.choice(["Conditions de paiement :", "Mode de règlement :", "Règlement :"])
            + " "
            + rng.choice(
                ["virement bancaire à 30 jours", "chèque ou virement", "à réception", "30 jours fin de mois"]
            ),
            None,
        )
        r += 1
    if rng.random() < 0.5:
        bank = (
            f"RIB : {digits(rng, 3)} {digits(rng, 3)} {digits(rng, 16)} {digits(rng, 2)}"
            if ma
            else f"IBAN : FR76 {digits(rng, 4)} {digits(rng, 4)} {digits(rng, 4)} {digits(rng, 4)}"
        )
        sh.put(r, first, bank, None, size=9)
        r += 1
    r += 1
    # pied de page : identifiants (O) et parfois l'adresse du fournisseur (VENDOR_ADDRESS)
    foot = " | ".join(([vendor] if rng.random() < 0.5 else []) + v_ids)
    sh.put(r, first, foot, None, size=8)  # le nom dans le pied de page reste O (convention de l'examen)
    r += 1
    if rng.random() < 0.3:
        sh.put(r, first, ", ".join(v_addr), "VENDOR_ADDRESS", size=8)
        r += 1

    if rng.random() < 0.15:  # deuxième feuille : conditions générales (que des O)
        ws2 = wb.create_sheet(rng.choice(["Conditions", "CGV"]))
        sh2 = Sheet(ws2, rng)
        ws2.column_dimensions["A"].width = 90
        sh2.put(1, 1, "Conditions générales de vente", None, bold=True)
        for i, t in enumerate(
            [
                "Tout retard de paiement entraîne des pénalités de retard.",
                "La marchandise reste notre propriété jusqu'au paiement intégral.",
                "En cas de litige, le tribunal de commerce est seul compétent.",
            ],
            start=3,
        ):
            sh2.put(i, 1, t, None)
        sheets = [sh, sh2]
    else:
        sheets = [sh]

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_id = f"synth-xlsx-{template}-{seed}"
    path = out_dir / f"{doc_id}.xlsx"
    wb.save(str(path))
    doc = parse_xlsx(path, doc_id=doc_id, split=split, source="synthetic-xlsx")
    stats = label_document(doc, {ws.title: s.labels for ws, s in ((s.ws, s) for s in sheets)})
    doc.stats = {"template": template, "items": len(items), "mismatch": stats, "total": str(total)}
    if not keep:
        path.unlink(missing_ok=True)
    return doc


def label_document(doc: Document, labels: dict[str, dict[str, Put]]) -> int:
    """Copie les étiquettes des cellules sur les mots relus. Renvoie le nombre de cellules mal alignées."""
    mismatch = 0
    for page in doc.pages:
        by_cell: dict[str, list] = {}
        for w in page.words:
            by_cell.setdefault(w.cell, []).append(w)
        keyed = []
        for ref, words in by_cell.items():
            sheet, _, coord = ref.rpartition("!")
            put = labels.get(sheet, {}).get(coord)
            tags: list[tuple[str | None, int]] = [(None, 0)] * len(words)
            if put is not None and put.segs:
                toks = [(t, f, k) for k, (txt, f) in enumerate(put.segs) for t in txt.split()]
                if [t for t, _, _ in toks] == [w.text for w in words]:
                    tags = [(f, put.inst * 100 + k) for _, f, k in toks]
                else:
                    mismatch += 1
            elif put is not None and put.field:
                for i, w in enumerate(words):
                    if put.field in AMOUNT_FIELDS and not NUMERIC.match(w.text):
                        tags[i] = ("CURRENCY" if put.field == "TOTAL" else None, put.inst * 100 + 99)
                    else:
                        tags[i] = (put.field, put.inst * 100)
            keyed += list(zip(words, tags, strict=True))
        tag_of = {id(w): t for w, t in keyed}
        prev = None
        for w in page.words:
            f, inst = tag_of.get(id(w), (None, 0))
            if f is None:
                w.label, prev = "O", None
                continue
            w.label = ("I-" if prev == (f, inst) else "B-") + f
            prev = (f, inst)
        doc.fields += fields_from_labels(page)
    return mismatch
