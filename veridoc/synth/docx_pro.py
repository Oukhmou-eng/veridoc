"""Factures Word (.docx) réalistes et variées, étiquetées pendant l'écriture (v13).

Les vraies factures Word sont faites avec des tableaux (souvent sans bordure) pour placer les blocs, des
tabulations pour aligner les montants, l'en-tête / le pied de page de Word pour le logo et les mentions
légales. Le générateur fait tout cela :
- en-tête : tableau 2 colonnes (fournisseur | titre + numéro / date), fournisseur centré, fournisseur dans
  l'en-tête Word, ou titre à gauche + bloc fournisseur décalé à droite ;
- numéro / date : lignes « libellé<TAB>valeur », petit tableau, ou phrase « Facture N° … du … » ;
- client : case de tableau à gauche / à droite, paragraphes décalés, ou une seule ligne ; parfois un bloc
  « Livrer à » (O) ;
- articles : mêmes jeux de colonnes que l'Excel (quantité en premier, intervenant, TTC par ligne, lots) ;
- totaux : petit tableau aligné à droite, lignes avec taquet droit, ou lignes en bas du tableau d'articles ;
- montant en lettres, conditions, banque ; pied de page Word (mentions légales, parfois l'adresse).

Chaque paragraphe / case est écrit avec ses morceaux étiquetés ; la source (« §3 », « T2.L4.C1 ») est la
même que celle que donne `parsers/docx.py`, les étiquettes sont donc copiées sans alignement approximatif.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from docx import Document as new_docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from faker import Faker

from veridoc.datasets.common import fields_from_labels
from veridoc.parsers.docx import parse_docx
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
from veridoc.synth.xlsx_pro import LOTS, MISSIONS, OUVRAGES, PRODUITS_PHARMA

Seg = tuple[str, str | None, int]  # (texte, champ, instance)
AMOUNT_FIELDS = {"SUBTOTAL", "TAX", "TOTAL", "ITEM_PRICE", "ITEM_UNIT_PRICE"}
ALIGN = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
}


MOIS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def q2(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fmt(x: Decimal, style: int) -> str:
    s = f"{abs(x):,.2f}"
    s = {0: s.replace(",", " ").replace(".", ","), 1: s.replace(",", ".").replace(".", ",", 0)}.get(style, "")
    if style == 1:
        ip, dp = f"{abs(x):.2f}".split(".")
        groups = []
        while len(ip) > 3:
            groups.insert(0, ip[-3:])
            ip = ip[:-3]
        s = ".".join([ip, *groups]) + "," + dp
    elif style == 2:
        s = f"{abs(x):.2f}".replace(".", ",")
    return ("-" if x < 0 else "") + s


@dataclass
class Item:
    desc: str
    ref: str
    unit: str
    qty: Decimal
    price: Decimal

    @property
    def total(self) -> Decimal:
        return q2(self.qty * self.price)


class Writer:
    """Écrit le document et retient les morceaux étiquetés de chaque source (« §3 », « T2.L4.C1 »)."""

    def __init__(self, rng: random.Random):
        self.d = new_docx()
        self.rng = rng
        self.labels: dict[str, list[Seg]] = {}
        self.n_par = 0
        self.n_tab = 0
        self.n_inst = 0

    def inst(self) -> int:
        self.n_inst += 1
        return self.n_inst

    @staticmethod
    def _runs(p, segs, size=None, bold=False, color=None):
        first = True
        for text, _f, _i in segs:
            if text == "\t":
                p.add_run().add_tab()
                first = True
                continue
            if text == "\n":  # retour à la ligne dans le même paragraphe (Maj+Entrée)
                p.add_run().add_break()
                first = True
                continue
            run = p.add_run(("" if first else " ") + text)
            first = False
            if size:
                run.font.size = Pt(size)
            run.bold = bold or None
            if color:
                run.font.color.rgb = RGBColor.from_string(color)

    def _record(self, src: str, segs: list[Seg]):
        self.labels.setdefault(src, []).extend(s for s in segs if s[0] not in ("\t", "\n"))

    def para(
        self,
        segs: list[Seg],
        *,
        align="left",
        size=None,
        bold=False,
        indent=None,
        tabs=None,
        space_after=None,
        color=None,
        container=None,
        src=None,
    ):
        """Paragraphe du corps (ou d'une case si container / src sont donnés)."""
        p = (container or self.d).add_paragraph()
        if (
            container is not None
            and len(container.paragraphs) == 2
            and not container.paragraphs[0].text
            and not container.paragraphs[0].runs
        ):
            container.paragraphs[0]._p.getparent().remove(container.paragraphs[0]._p)  # case vide au départ
        p.alignment = ALIGN[align]
        if indent:
            p.paragraph_format.left_indent = Cm(indent)
        if space_after is not None:
            p.paragraph_format.space_after = Pt(space_after)
        for pos, kind in tabs or []:
            p.paragraph_format.tab_stops.add_tab_stop(Cm(pos), kind)
        self._runs(p, segs, size, bold, color)
        if container is None:
            self.n_par += 1
            src = f"§{self.n_par}"
        self._record(src, segs)
        return p

    def empty(self):
        self.d.add_paragraph()
        self.n_par += 1

    def table(self, rows: int, cols: int, widths_cm: list[float], *, align=None, borders=True):
        t = self.d.add_table(rows=rows, cols=cols)
        self.n_tab += 1
        t.autofit = False
        if borders:
            t.style = self.d.styles["Table Grid"]
        if align == "right":
            t.alignment = WD_TABLE_ALIGNMENT.RIGHT
        elif align == "center":
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
        grid = t._tbl.tblGrid
        for gc, w in zip(grid.findall(qn("w:gridCol")), widths_cm, strict=False):
            gc.set(qn("w:w"), str(int(w / 2.54 * 1440)))
        for row in t.rows:
            for cell, w in zip(row.cells, widths_cm, strict=False):
                cell.width = Cm(w)
        return t, self.n_tab

    def cell(self, t, tno: int, r: int, c: int, segs: list[Seg], **kw):
        cell = t.cell(r, c)
        first = cell.paragraphs[0]
        if not first.runs and not first.text:
            first.alignment = ALIGN[kw.get("align", "left")]
            if kw.get("tabs"):
                for pos, kind in kw["tabs"]:
                    first.paragraph_format.tab_stops.add_tab_stop(Cm(pos), kind)
            self._runs(first, segs, kw.get("size"), kw.get("bold", False), kw.get("color"))
            self._record(f"T{tno}.L{r + 1}.C{self._grid_col(t, r, c) + 1}", segs)
            return first
        p = cell.add_paragraph()
        p.alignment = ALIGN[kw.get("align", "left")]
        self._runs(p, segs, kw.get("size"), kw.get("bold", False), kw.get("color"))
        self._record(f"T{tno}.L{r + 1}.C{self._grid_col(t, r, c) + 1}", segs)
        return p

    @staticmethod
    def _grid_col(t, r: int, c: int) -> int:
        """Colonne de grille de la case (r, c) en comptant les fusions horizontales avant elle."""
        tc_target = t.cell(r, c)._tc
        col = 0
        for tc in t.rows[r]._tr.tc_lst:
            if tc is tc_target:
                return col
            pr = tc.tcPr
            col += int(pr.gridSpan.val) if pr is not None and pr.gridSpan is not None else 1
        return c

    def shade(self, cell, color: str):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), color)
        tcPr.append(shd)


def generate_docx_invoice(seed: int, out_dir: str | Path, keep: bool = True) -> Document:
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
    astyle = rng.choice([0, 0, 0, 1, 2])

    def money(x: Decimal) -> str:
        return fmt(x, astyle)

    def company() -> str:
        if ma:
            return ma_company(rng)
        n = fake.company()
        return n if rng.random() < 0.5 else f"{n} {rng.choice(['SARL', 'SAS', 'SA', 'EURL'])}"

    def address() -> list[str]:
        return ma_address(rng) if ma else [fake.street_address(), f"{fake.postcode()} {fake.city()}"]

    def ids() -> list[str]:
        if ma:
            return [
                f"ICE : {digits(rng, 15)}",
                f"RC : {rng.randint(10000, 699999)}",
                f"IF : {digits(rng, 8)}",
            ]
        return [f"SIRET : {fake.siret()}", f"TVA : FR{digits(rng, 11)}"]

    vendor, v_addr, v_ids = company(), address(), ids()
    client = (
        company()
        if rng.random() < 0.8
        else (f"{rng.choice(['M.', 'Mme', 'Monsieur', 'Madame'])} {fake.last_name()}")
    )
    c_addr = address()
    d = date(2022, 1, 1) + timedelta(days=rng.randrange(5 * 365))
    due = d + timedelta(days=rng.choice([0, 15, 30, 30, 45, 60])) if rng.random() < 0.75 else None
    num = rng.choice(["FA-{y}-{n:04d}", "F{y}{n:05d}", "{n:03d}/{y}", "FAC{yy}-{n:03d}", "N{n:06d}"]).format(
        y=d.year, yy=str(d.year)[2:], n=rng.randint(1, 9999)
    )
    date_txt = rng.choice(
        [
            lambda x: x.strftime("%d/%m/%Y"),
            lambda x: x.strftime("%d-%m-%Y"),
            lambda x: f"{x.day} {MOIS[x.month - 1]} {x.year}",
        ]
    )

    cols_kind = rng.randrange(8)
    pool = {5: MISSIONS, 7: OUVRAGES}.get(cols_kind) or (
        PRODUITS_PHARMA if rng.random() < 0.1 else rng.choice([PRESTATIONS, FOURNITURES])
    )
    items = []
    for _ in range(rng.randint(1, 9)):
        qty = (
            Decimal(rng.choice([1, 1, 1, 2, 3, 4, 5, 10, 12, 20]))
            if rng.random() < 0.85
            else Decimal(rng.randint(5, 400)) / 4
        )
        price = Decimal(rng.randint(500, 2_500_000 if pool is not FOURNITURES else 300_000)) / 100
        items.append(
            Item(
                rng.choice(pool),
                f"{rng.choice(['ART', 'REF', 'P'])}-{digits(rng, 4)}",
                rng.choice(UNITES),
                qty,
                price,
            )
        )
    subtotal = sum((it.total for it in items), Decimal(0))
    tax = q2(subtotal * rate / 100)
    total = subtotal + tax

    lay = {
        "header": rng.randrange(4),  # 0 tableau 2 colonnes, 1 centré, 2 en-tête Word, 3 titre + bloc à droite
        "meta": rng.randrange(3),  # 0 libellé<TAB>valeur, 1 petit tableau, 2 phrase
        "client": rng.randrange(4),  # 0 case droite, 1 case gauche, 2 paragraphes décalés, 3 une ligne
        "cols": cols_kind,
        "totals": rng.randrange(3),  # 0 tableau à droite, 1 taquet droit, 2 dans le tableau d'articles
        "ship": rng.random() < 0.2,
        "lots": cols_kind == 7 or rng.random() < 0.1,
        "borders": rng.random() < 0.7,
    }
    template = hashlib.sha1(repr(sorted(lay.items())).encode()).hexdigest()[:8]
    split = "test" if int(template, 16) % 100 < 20 else "train"

    w = Writer(rng)
    doc = w.d
    base = rng.choice([9, 10, 10, 11])
    doc.styles["Normal"].font.size = Pt(base)
    doc.styles["Normal"].paragraph_format.space_after = Pt(rng.choice([0, 0, 2, 4]))
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    margin = rng.uniform(1.5, 2.5)
    sec.left_margin = sec.right_margin = Cm(margin)
    sec.top_margin = sec.bottom_margin = Cm(rng.uniform(1.2, 2.2))
    avail = 21 - 2 * margin
    accent = rng.choice(["1F3A5F", "0B5345", "7B241C", "2C2C2C", "4A235A", None])
    title = rng.choice(["FACTURE", "Facture", "FACTURE", "NOTE D'HONORAIRES", "FACTURE N°"])

    def vendor_segs() -> list[list[Seg]]:
        """Bloc fournisseur : liste de lignes (chaque ligne = segments)."""
        lines = [[(vendor, "VENDOR_NAME", w.inst())]]
        if rng.random() < 0.35:
            lines.append([(tagline(rng), None, 0)])
        i = w.inst()
        lines += [[(a, "VENDOR_ADDRESS", i)] for a in v_addr]
        if rng.random() < 0.6:
            tel = (
                f"Tél : +212 5 {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)}"
                if ma
                else f"Tél : {fake.phone_number()}"
            )
            lines.append([(tel, None, 0)])
        return lines

    meta = [
        (rng.choice(["N° facture :", "Facture N° :", "Numéro :", "N° :"]), num, "INVOICE_NUMBER"),
        (rng.choice(["Date :", "Date de facture :", "Date d'émission :", "Le :"]), date_txt(d), "DATE"),
    ]
    if due:
        meta.append(
            (
                rng.choice(["Échéance :", "Date d'échéance :", "À régler avant le :"]),
                date_txt(due),
                "DUE_DATE",
            )
        )
    if rng.random() < 0.4:
        meta.append(
            (
                rng.choice(["Réf. client :", "Bon de commande :", "Code client :"]),
                f"{rng.choice(['CL', 'BC'])}-{digits(rng, 5)}",
                None,
            )
        )

    def meta_lines() -> list[list[Seg]]:
        if lay["meta"] == 2:
            out = [
                [
                    (rng.choice(["Facture N°", "FACTURE N°", "Facture n°"]), None, 0),
                    (num, "INVOICE_NUMBER", w.inst()),
                    ("du", None, 0),
                    (date_txt(d), "DATE", w.inst()),
                ]
            ]
            if due:
                out.append([("Échéance :", None, 0), (date_txt(due), "DUE_DATE", w.inst())])
            return out
        return [[(lab, None, 0), ("\t", None, 0), (val, fld, w.inst())] for lab, val, fld in meta]

    def write_lines(lines, **kw):
        for line in lines:
            w.para(line, **kw)

    # ------------------------------------------------------------------ en-tête
    h = lay["header"]
    size_name = base + rng.choice([4, 6, 8])
    if h == 0:
        t, tno = w.table(1, 2, [avail * 0.55, avail * 0.45], borders=False)
        for k, line in enumerate(vendor_segs()):
            w.cell(
                t,
                tno,
                0,
                0,
                line,
                size=size_name if k == 0 else None,
                bold=k == 0,
                color=accent if k == 0 else None,
            )
        w.cell(t, tno, 0, 1, [(title, None, 0)], align="right", size=base + 8, bold=True, color=accent)
        if lay["meta"] == 1:
            lay["meta"] = 0
        for line in meta_lines():
            w.cell(
                t,
                tno,
                0,
                1,
                line,
                align="right" if lay["meta"] == 2 else "left",
                tabs=[(avail * 0.45 - 0.4, WD_TAB_ALIGNMENT.RIGHT)],
            )
        w.empty()
    elif h in (1, 2):
        lines = vendor_segs()
        if h == 1:
            for k, line in enumerate(lines):
                w.para(
                    line,
                    align="center",
                    size=size_name if k == 0 else None,
                    bold=k == 0,
                    color=accent if k == 0 else None,
                )
        else:  # dans l'en-tête Word
            hdr = sec.header
            hdr.is_linked_to_previous = False
            hp = hdr.paragraphs[0]
            for k, line in enumerate(lines):
                p = hp if k == 0 else hdr.add_paragraph()
                w._runs(p, line, size=size_name if k == 0 else base - 1, bold=k == 0)
                w._record(f"en-tête §{k + 1}", line)
        w.empty()
        w.para(
            [(title, None, 0)], align=rng.choice(["left", "center"]), size=base + 8, bold=True, color=accent
        )
        h_meta = True
    else:
        w.para([(title, None, 0)], size=base + 10, bold=True, color=accent)
        for k, line in enumerate(vendor_segs()):
            w.para(line, indent=avail * 0.55, size=base + 3 if k == 0 else None, bold=k == 0, space_after=0)
        w.empty()
        h_meta = True
    if h != 0:
        if lay["meta"] == 1:
            t, tno = w.table(2, len(meta), [avail / len(meta)] * len(meta), borders=True)
            for j, (lab, val, fld) in enumerate(meta):
                w.cell(t, tno, 0, j, [(lab.rstrip(" :"), None, 0)], bold=True, align="center")
                w.cell(t, tno, 1, j, [(val, fld, w.inst())], align="center")
        else:
            write_lines(
                meta_lines(), tabs=[(rng.choice([4.0, 4.5, 5.0]), WD_TAB_ALIGNMENT.LEFT)], space_after=0
            )
        w.empty()
    _ = h_meta if h != 0 else None

    # ------------------------------------------------------------------ client
    def client_lines() -> list[list[Seg]]:
        out = [
            [(rng.choice(["Client :", "Facturé à :", "FACTURER À", "Destinataire :", "Doit :"]), None, 0)],
            [(client, "CUSTOMER_NAME", w.inst())],
        ]
        i = w.inst()
        out += [[(a, "CUSTOMER_ADDRESS", i)] for a in c_addr]
        if rng.random() < 0.4:
            out.append([(f"ICE : {digits(rng, 15)}" if ma else f"SIRET : {fake.siret()}", None, 0)])
        return out

    def ship_lines() -> list[list[Seg]]:
        out = [
            [(rng.choice(["Livrer à :", "Adresse de livraison :", "Lieu d'intervention :"]), None, 0)],
            [
                (
                    f"{rng.choice(['M.', 'Mme'])} {fake.last_name()} — "
                    f"{rng.choice(['réception', 'magasin', 'service technique'])}",
                    None,
                    0,
                )
            ],
        ]
        out += [[(a, None, 0)] for a in address()]
        return out

    cl = lay["client"]
    if cl in (0, 1):
        t, tno = w.table(1, 2, [avail / 2, avail / 2], borders=rng.random() < 0.4)
        ci = 1 if cl == 0 else 0
        for k, line in enumerate(client_lines()):
            w.cell(t, tno, 0, ci, line, bold=k == 1 and rng.random() < 0.5)
        if lay["ship"]:
            for line in ship_lines():
                w.cell(t, tno, 0, 1 - ci, line)
        w.empty()
    elif cl == 2:
        for line in client_lines():
            w.para(line, indent=avail * rng.choice([0.5, 0.55, 0.6]), space_after=0)
        w.empty()
    else:
        w.para(
            [
                (rng.choice(["Client :", "Facturé à :"]), None, 0),
                (client, "CUSTOMER_NAME", w.inst()),
                ("—", None, 0),
                (", ".join(c_addr), "CUSTOMER_ADDRESS", w.inst()),
            ]
        )
        w.empty()
    if rng.random() < 0.3:
        w.para(
            [(f"Objet : {rng.choice(['Travaux', 'Fourniture de matériel', 'Prestations du mois'])}", None, 0)]
        )

    # ------------------------------------------------------------------ articles
    col_sets = [
        ["desc", "qty", "price", "total"],
        ["ref", "desc", "qty", "price", "total"],
        ["desc", "unit", "qty", "price", "total"],
        ["ref", "desc", "unit", "qty", "price", "vat", "total"],
        ["qty", "desc", "price", "total"],
        ["who", "desc", "qty", "price", "total"],
        ["ref", "desc", "qty", "price", "vat", "total", "ttc"],
        ["num", "desc", "unit", "qty", "price", "total"],
    ]
    cols = col_sets[cols_kind]
    rel = {
        "ref": 2.2,
        "desc": 7.5,
        "unit": 1.3,
        "qty": 1.4,
        "price": 2.6,
        "vat": 1.4,
        "total": 2.8,
        "who": 4.0,
        "num": 1.1,
        "ttc": 2.6,
    }
    tot_w = sum(rel[c] for c in cols)
    widths = [rel[c] / tot_w * avail for c in cols]
    heads = {
        "ref": ["Réf.", "Code"],
        "desc": ["Désignation", "Description", "Libellé"],
        "unit": ["Unité", "U"],
        "qty": ["Qté", "Quantité"],
        "price": ["P.U. HT", "Prix unitaire", "PU HT"],
        "vat": ["TVA"],
        "total": ["Montant HT", "Total HT", "Montant"],
        "who": ["Intervenant", "Consultant"],
        "num": ["N°", "Poste"],
        "ttc": ["Montant TTC", "Total TTC"],
    }
    if "who" in cols:
        heads["qty"], heads["price"] = ["Heures", "Jours"], ["Taux horaire", "Tarif jour"]
    lot_breaks: dict[int, str] = {}
    if lay["lots"] and len(items) >= 2:
        n_lots = min(len(items), rng.randint(2, 3))
        cuts = sorted(rng.sample(range(1, len(items)), n_lots - 1))
        names = rng.sample(LOTS, n_lots)
        lot_breaks = {0: names[0], **{c: names[i + 1] for i, c in enumerate(cuts)}}
    n_rows = 1 + len(items) + 2 * len(lot_breaks) + (3 if lay["totals"] == 2 else 0)
    t, tno = w.table(n_rows, len(cols), widths, borders=lay["borders"])
    fill = rng.choice(["DDDDDD", "D9E1F2", None])
    for j, c in enumerate(cols):
        w.cell(t, tno, 0, j, [(rng.choice(heads[c]), None, 0)], bold=True, align="center")
        if fill:
            w.shade(t.cell(0, j), fill)
    people = [
        f"{rng.choice(['Salma', 'Youssef', 'Nadia', 'Karim', 'Julie'])} {fake.last_name()}" for _ in range(3)
    ]
    cur_in_cells = rng.random() < 0.25
    r = 1
    lot_items: list[Item] = []
    lot_name = ""

    def lot_total_row(r: int) -> int:
        cell = t.cell(r, 0).merge(t.cell(r, len(cols) - 2))
        w.cell(
            t, tno, r, 0, [(f"Sous-total {lot_name.split(':')[0].strip().lower()}", None, 0)], align="right"
        )
        _ = cell
        w.cell(
            t,
            tno,
            r,
            len(cols) - 1 if cols[-1] == "total" else cols.index("total"),
            [(money(sum((x.total for x in lot_items), Decimal(0))), None, 0)],
            align="right",
        )
        return r + 1

    for k, it in enumerate(items):
        if k in lot_breaks:
            if lot_items:
                r = lot_total_row(r)
            lot_name, lot_items = lot_breaks[k], []
            t.cell(r, 0).merge(t.cell(r, len(cols) - 1))
            w.cell(t, tno, r, 0, [(lot_name, None, 0)], bold=True)
            r += 1
        lot_items.append(it)
        for j, c in enumerate(cols):
            suffix = [(cur, None, 0)] if cur_in_cells else []
            if c == "desc":
                segs = [(it.desc, "ITEM_DESC", w.inst())]
            elif c == "ref":
                segs = [(it.ref, None, 0)]
            elif c == "unit":
                segs = [(it.unit, None, 0)]
            elif c == "num":
                segs = [(f"{max(1, len([b for b in lot_breaks if b <= k]))}.{len(lot_items)}", None, 0)]
            elif c == "who":
                segs = [(rng.choice(people), None, 0)]
            elif c == "qty":
                q = it.qty
                segs = [(str(int(q)) if q == int(q) else fmt(q, 2), "ITEM_QTY", w.inst())]
            elif c == "price":
                segs = [(money(it.price), "ITEM_UNIT_PRICE", w.inst())] + suffix
            elif c == "vat":
                segs = [(f"{rate:g} %".replace(".", ","), None, 0)]
            elif c == "total":
                segs = [(money(it.total), "ITEM_PRICE", w.inst())] + suffix
            else:
                segs = [(money(q2(it.total * (1 + rate / 100))), None, 0)] + suffix
            w.cell(
                t,
                tno,
                r,
                j,
                segs,
                align="right"
                if c in ("qty", "price", "total", "ttc", "vat")
                else ("center" if c in ("unit", "num") else "left"),
            )
        r += 1
    if lot_breaks and lot_items:
        r = lot_total_row(r)

    tot_lines = [
        (rng.choice(["Total HT", "TOTAL HT", "Montant HT", "Sous-total"]), subtotal, "SUBTOTAL"),
        (rng.choice([f"TVA {rate:g} %", f"TVA ({rate:g}%)", "Montant TVA"]).replace(".", ","), tax, "TAX"),
        (rng.choice(["Total TTC", "TOTAL TTC", "Net à payer", "NET À PAYER TTC"]), total, "TOTAL"),
    ]
    with_cur = rng.random() < 0.7

    def amount_segs(x: Decimal, fld: str) -> list[Seg]:
        segs = [(money(x), fld, w.inst())]
        if with_cur:
            segs.append((cur, "CURRENCY" if fld == "TOTAL" else None, w.inst()))
        return segs

    if lay["totals"] == 2:  # lignes en bas du tableau d'articles
        tcol = cols.index("total")
        for lab, x, fld in tot_lines:
            t.cell(r, 0).merge(t.cell(r, tcol - 1))
            w.cell(t, tno, r, 0, [(lab, None, 0)], align="right", bold=fld == "TOTAL")
            w.cell(t, tno, r, tcol, amount_segs(x, fld), align="right", bold=fld == "TOTAL")
            r += 1
        w.empty()
    elif lay["totals"] == 0:  # petit tableau aligné à droite
        w.empty()
        t2, tno2 = w.table(3, 2, [avail * 0.22, avail * 0.2], align="right", borders=rng.random() < 0.6)
        for i, (lab, x, fld) in enumerate(tot_lines):
            w.cell(t2, tno2, i, 0, [(lab, None, 0)], bold=fld == "TOTAL")
            w.cell(t2, tno2, i, 1, amount_segs(x, fld), align="right", bold=fld == "TOTAL")
        w.empty()
    else:  # lignes avec taquet droit
        w.empty()
        for lab, x, fld in tot_lines:
            w.para(
                [(lab, None, 0), ("\t", None, 0)] + amount_segs(x, fld),
                indent=avail * 0.5,
                tabs=[(avail * 0.5 - 0.2, WD_TAB_ALIGNMENT.RIGHT)],
                bold=fld == "TOTAL",
                space_after=0,
            )
        w.empty()

    if ma and rng.random() < 0.5:
        ent, cts = int(total), int((total - int(total)) * 100)
        words = f"{en_lettres(ent)} {'dirhams' if cur != '€' else 'euros'}" + (
            f" et {en_lettres(cts)} centimes" if cts else ""
        )
        w.para([(f"Arrêtée la présente facture à la somme de : {words} TTC.", None, 0)])
    if rng.random() < 0.6:
        w.para(
            [
                (
                    rng.choice(["Conditions de paiement :", "Mode de règlement :"])
                    + " "
                    + rng.choice(["virement à 30 jours", "chèque ou virement", "à réception"]),
                    None,
                    0,
                )
            ]
        )
    if rng.random() < 0.5:
        bank = (
            f"RIB : {digits(rng, 3)} {digits(rng, 3)} {digits(rng, 16)} {digits(rng, 2)}"
            if ma
            else f"IBAN : FR76 {digits(rng, 4)} {digits(rng, 4)} {digits(rng, 4)}"
        )
        w.para([(bank, None, 0)])

    # pied de page Word : mentions légales (O), parfois l'adresse du fournisseur
    ftr = sec.footer
    ftr.is_linked_to_previous = False
    lines = [[(" | ".join(([vendor] if rng.random() < 0.5 else []) + v_ids), None, 0)]]
    if rng.random() < 0.35 or h == 2 and rng.random() < 0.5:
        lines.append([(", ".join(v_addr), "VENDOR_ADDRESS", w.inst())])
    for k, line in enumerate(lines):
        p = ftr.paragraphs[0] if k == 0 else ftr.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        w._runs(p, line, size=max(7, base - 2))
        w._record(f"pied §{k + 1}", line)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_id = f"synth-docx-{template}-{seed}"
    path = out_dir / f"{doc_id}.docx"
    doc.save(str(path))
    parsed = parse_docx(path, doc_id=doc_id, split=split, source="synthetic-docx")
    bad = label_words(parsed, w.labels)
    parsed.stats = {"template": template, "mismatch": bad, "items": len(items), "total": str(total)}
    if not keep:
        path.unlink(missing_ok=True)
    return parsed


def label_words(doc: Document, labels: dict[str, list[Seg]]) -> int:
    """Copie les étiquettes (source -> morceaux) sur les mots relus. Renvoie le nombre de sources ratées."""
    bad = 0
    for page in doc.pages:
        by_src: dict[str, list] = {}
        for wd in page.words:
            by_src.setdefault(wd.cell, []).append(wd)
        tag: dict[int, tuple[str | None, int]] = {}
        for src, words in by_src.items():
            segs = labels.get(src, [])
            toks = [(t, f, i) for txt, f, i in segs for t in txt.split()]
            if [t for t, _, _ in toks] != [wd.text for wd in words]:
                bad += 1
                continue
            for wd, (_, f, i) in zip(words, toks, strict=True):
                tag[id(wd)] = (f, i)
        prev = None
        for wd in page.words:
            f, i = tag.get(id(wd), (None, 0))
            if f is None:
                wd.label, prev = "O", None
                continue
            wd.label = ("I-" if prev == (f, i) else "B-") + f
            prev = (f, i)
        doc.fields += fields_from_labels(page)
    return bad
