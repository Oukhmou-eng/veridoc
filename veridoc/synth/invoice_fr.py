"""Générateur de factures françaises synthétiques, annotées automatiquement.

Principe : on choisit nous-mêmes chaque valeur (fournisseur, date, montants…) et l'endroit où
on l'écrit dans le PDF. On connaît donc l'étiquette et la boîte de chaque mot sans rien annoter.

Ce qui varie d'une facture à l'autre :
- les valeurs (Faker fr_FR : sociétés, adresses, SIRET, TVA intracommunautaire, IBAN…) ;
- la mise en page : côté du fournisseur, position du bloc « numéro / date », libellés
  (« Total HT » ou « Montant HT », « Net à payer »…), police, taille, marges, nombre de lignes ;
- le format des dates (12/03/2026, 12 mars 2026, 2026-03-12) et des montants (1 234,56 €).

Le client est étiqueté à part (CUSTOMER_NAME, CUSTOMER_ADDRESS) : le modèle doit apprendre que
l'adresse du client n'est pas celle du fournisseur. SIRET, IBAN et libellés restent "O".

Les choix de mise en page forment un « gabarit » (template_id). Pour éviter la fuite de données,
on sépare train / test par gabarit, pas par facture (voir split_for_template).
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from faker import Faker
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from veridoc.datasets.common import fields_from_labels
from veridoc.parsers.pdf_digital import parse_pdf
from veridoc.schema import Document, Page, Word, normalize_bbox
from veridoc.synth.align import Written, relabel_page

FONTS = [("Helvetica", "Helvetica-Bold"), ("Times-Roman", "Times-Bold"), ("Courier", "Courier-Bold")]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
        "octobre", "novembre", "décembre"]
PRODUITS = [
    "Prestation de conseil", "Développement logiciel", "Maintenance annuelle", "Licence logiciel",
    "Formation Python", "Audit de sécurité", "Hébergement serveur", "Ramette papier A4",
    "Cartouche d'encre noire", "Écran 24 pouces", "Clavier sans fil", "Câble HDMI 2 m",
    "Location de matériel", "Frais de déplacement", "Nettoyage des locaux", "Livraison",
    "Abonnement mensuel", "Support technique", "Installation sur site", "Traduction de documents",
]
TVA_RATES = [Decimal("20"), Decimal("10"), Decimal("5.5")]

# Variantes de libellés (le modèle ne doit pas dépendre d'un seul mot-clé)
TITLES = ["FACTURE", "Facture", "FACTURE N°"]
NUM_LABELS = ["N° de facture :", "Facture n° :", "Numéro :", "Réf. facture :"]
DATE_LABELS = ["Date :", "Date de facture :", "Émise le :", "Date d'émission :"]
DUE_LABELS = ["Échéance :", "Date d'échéance :", "À régler avant le :", "Payable le :"]
HT_LABELS = ["Total HT", "Montant HT", "Sous-total HT"]
TVA_LABELS = ["TVA", "Montant TVA", "TVA collectée"]
TTC_LABELS = ["Total TTC", "Net à payer", "Montant TTC"]
DESC_HEADS = ["Désignation", "Description", "Article", "Libellé", "Prestation"]
QTY_HEADS = ["Qté", "Quantité", "Qte", "Nb"]
UNIT_HEADS = ["PU HT", "Prix unitaire", "P.U. HT", "Prix HT"]
LINE_HEADS = ["Total HT", "Montant HT", "Montant", "Total"]
OBJETS = ["Développement du site internet", "Maintenance trimestrielle", "Fournitures de bureau",
          "Mission d'accompagnement", "Renouvellement du parc informatique", "Formation des équipes"]
REGLEMENTS = ["virement bancaire", "chèque", "carte bancaire", "prélèvement", "espèces"]


@dataclass(frozen=True)
class Layout:
    vendor_right: bool
    meta_top_right: bool
    font: int
    title: int
    num_label: int
    date_label: int
    due_label: int
    ht_label: int
    tva_label: int
    ttc_label: int
    date_style: int  # 0 = 12/03/2026, 1 = 12 mars 2026, 2 = 2026-03-12
    euro_suffix: bool  # « 12,50 € » ou « 12,50 EUR »
    amount_style: int  # 0 = 1 234,56   1 = 1234,56   2 = 1.234,56
    col_variant: int  # 0 = désignation/qté/PU/total, 1 = + colonne référence, 2 = PU avant qté + colonne TVA
    title_pos: int  # 0 = gauche, 1 = centre, 2 = droite
    extra_block: bool  # bloc de texte libre (objet, commande du…, règlement) : pièges avec dates et nombres

    @property
    def template_id(self) -> str:
        """Le gabarit = la structure visuelle (côté, bloc méta, police, titre), pas les libellés."""
        key = (f"{self.vendor_right:d}-{self.meta_top_right:d}-{self.font}-{self.title}-"
               f"{self.col_variant}-{self.title_pos}")
        return hashlib.sha1(key.encode()).hexdigest()[:8]


def random_layout(rng: random.Random) -> Layout:
    return Layout(
        vendor_right=rng.random() < 0.3,
        meta_top_right=rng.random() < 0.6,  # ignoré si le fournisseur est déjà à droite
        font=rng.randrange(len(FONTS)),
        title=rng.randrange(len(TITLES)),
        num_label=rng.randrange(len(NUM_LABELS)),
        date_label=rng.randrange(len(DATE_LABELS)),
        due_label=rng.randrange(len(DUE_LABELS)),
        ht_label=rng.randrange(len(HT_LABELS)),
        tva_label=rng.randrange(len(TVA_LABELS)),
        ttc_label=rng.randrange(len(TTC_LABELS)),
        date_style=rng.randrange(3),
        euro_suffix=rng.random() < 0.8,
        amount_style=rng.choice([0, 0, 1, 2]),
        col_variant=rng.randrange(3),
        title_pos=rng.randrange(3),
        extra_block=rng.random() < 0.6,
    )


def split_for_template(template_id: str, test_share: float = 0.2) -> str:
    """Répartition stable par gabarit : un même gabarit est toujours dans le même split."""
    bucket = int(template_id, 16) % 100
    return "test" if bucket < test_share * 100 else "train"


def fmt_amount(x: Decimal, style: int = 0) -> str:
    """Montant au format français. 1234.5 -> « 1 234,50 » (style 0), « 1234,50 » (1), « 1.234,50 » (2).

    Avec le style 0, « 1 234,50 » devient deux mots (« 1 » et « 234,50 ») : c'est ce qu'on
    obtient aussi en lisant une vraie facture. Les deux mots portent le même champ (B- puis I-).
    """
    s = f"{x.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}"  # 1,234.50
    thousands = {0: " ", 1: "", 2: "."}[style]
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", thousands)


def fmt_date(d: date, style: int) -> str:
    if style == 0:
        return d.strftime("%d/%m/%Y")
    if style == 1:
        return f"{d.day} {MOIS[d.month - 1]} {d.year}"
    return d.isoformat()


class _Writer:
    """Écrit du texte dans le PDF et note la boîte et l'étiquette de chaque mot."""

    def __init__(self, canvas: Canvas, width: float, height: float):
        self.c, self.w, self.h = canvas, width, height
        self.words: list[Word] = []

    def text(self, x: float, y_top: float, text: str, font: str, size: float,
             field: str | None = None, align_right: bool = False) -> float:
        """Écrit `text` avec le haut de la ligne à y_top (repère haut-gauche, en points).
        Renvoie la largeur écrite. `field` = champ VeriDoc des mots, None = "O"."""
        total = stringWidth(text, font, size)
        x0 = x - total if align_right else x
        baseline = self.h - y_top - size * 0.8  # reportlab compte y depuis le bas
        self.c.setFont(font, size)
        self.c.drawString(x0, baseline, text)
        cursor = x0
        space = stringWidth(" ", font, size)
        first = True
        for token in text.split(" "):
            if not token:
                cursor += space
                continue
            tw = stringWidth(token, font, size)
            label = "O" if field is None else f"{'B' if first else 'I'}-{field}"
            first = False
            box = normalize_bbox(cursor, y_top, cursor + tw, y_top + size, self.w, self.h)
            self.words.append(Word(text=token, bbox=box, label=label))
            cursor += tw + space
        return total


def generate_invoice(seed: int, out_dir: str | Path) -> Document:
    """Génère une facture PDF dans out_dir et renvoie son Document annoté."""
    rng = random.Random(seed)
    fake = Faker("fr_FR")
    fake.seed_instance(seed)
    lay = random_layout(rng)
    regular, bold = FONTS[lay.font]
    size = rng.choice([8.5, 9, 9.5, 10])
    W, H = A4
    margin = rng.uniform(36, 60)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_id = f"synth-fr-{lay.template_id}-{seed}"
    pdf_path = out_dir / f"{doc_id}.pdf"
    c = Canvas(str(pdf_path), pagesize=A4)
    wr = _Writer(c, W, H)
    lh = size * 1.45  # hauteur de ligne

    # --- valeurs ---
    vendor = fake.company()
    if not vendor.endswith((" SA", " SARL", " SAS", " S.A.", " S.A.R.L.", " EURL")):
        vendor += rng.choice(["", " SARL", " SAS", " SA", " EURL"])
    vendor_addr = [fake.street_address(), f"{fake.postcode()} {fake.city()}"]
    client = fake.company()
    client_addr = [fake.street_address(), f"{fake.postcode()} {fake.city()}"]
    inv_num = rng.choice(["FA-{y}-{n:04d}", "F{y}{n:05d}", "{y}-{n:03d}", "INV-{n:06d}"]).format(
        y=rng.randint(2022, 2026), n=rng.randint(1, 99999))
    d = date(2022, 1, 1) + timedelta(days=rng.randrange(5 * 365))
    due = d + timedelta(days=rng.choice([0, 15, 30, 45, 60]))
    rate = rng.choice(TVA_RATES)
    euro = "€" if lay.euro_suffix else "EUR"

    # --- en-tête : fournisseur et client ---
    left, right = margin, W - margin
    vx, cx = (right, left) if lay.vendor_right else (left, right)
    y = margin
    wr.text(vx, y, vendor, bold, size + 3, "VENDOR_NAME", align_right=lay.vendor_right)
    y += lh * 1.4
    for i, line in enumerate(vendor_addr):
        # l'adresse sur deux lignes = un seul champ : B- sur le premier mot seulement
        start = len(wr.words)
        wr.text(vx, y, line, regular, size, "VENDOR_ADDRESS", align_right=lay.vendor_right)
        if i > 0:
            wr.words[start].label = "I-VENDOR_ADDRESS"
        y += lh
    vat_number = f"FR{rng.randint(10, 99)}{fake.siren().replace(' ', '')}"
    for line in (f"SIRET : {fake.siret()}", f"TVA intracom. : {vat_number}", f"Tél. : {fake.phone_number()}"):
        wr.text(vx, y, line, regular, size - 1, None, align_right=lay.vendor_right)
        y += lh

    y_client = margin + lh * 6.5
    client_lines = [("Facturé à :", None), (client, "CUSTOMER_NAME")] + [
        (line, "CUSTOMER_ADDRESS") for line in client_addr]
    for i, (line, field) in enumerate(client_lines):
        start = len(wr.words)
        wr.text(cx, y_client + i * lh, line, bold if i == 1 else regular, size, field,
                align_right=not lay.vendor_right)
        if i == 3:  # 2e ligne de l'adresse : même champ que la 1re, donc I-
            wr.words[start].label = "I-CUSTOMER_ADDRESS"

    # --- titre et méta (numéro, dates) ---
    y = margin + lh * 12
    title = TITLES[lay.title]
    title_w = stringWidth(title, bold, size + 8)
    tx = [left, (left + right - title_w) / 2, right][lay.title_pos]
    wr.text(tx, y, title, bold, size + 8, None, align_right=lay.title_pos == 2)
    meta = [
        (NUM_LABELS[lay.num_label], inv_num, "INVOICE_NUMBER"),
        (DATE_LABELS[lay.date_label], fmt_date(d, lay.date_style), "DATE"),
        (DUE_LABELS[lay.due_label], fmt_date(due, lay.date_style), "DUE_DATE"),
    ]
    if lay.meta_top_right and not lay.vendor_right:
        my = margin
        for lab, val, field in meta:
            vw = stringWidth(val, regular, size)
            wr.text(right - vw - 6, my, lab, bold, size, None, align_right=True)
            wr.text(right, my, val, regular, size, field, align_right=True)
            my += lh
        y += lh * 2.2
    else:
        y += lh * 2.2
        for lab, val, field in meta:
            lw = wr.text(left, y, lab, bold, size, None)
            wr.text(left + lw + 6, y, val, regular, size, field)
            y += lh
        y += lh * 0.8

    # --- bloc libre : des dates et des nombres qui ne sont PAS des champs (pièges) ---
    if lay.extra_block:
        y += lh * 0.5
        other_date = d - timedelta(days=rng.randint(3, 60))
        lines = [f"Objet : {rng.choice(OBJETS)}",
                 f"Commande n° {rng.randint(100, 99999)} du {fmt_date(other_date, lay.date_style)}",
                 f"Mode de règlement : {rng.choice(REGLEMENTS)}"]
        for line in rng.sample(lines, rng.randint(1, 3)):
            wr.text(left, y, line, regular, size, None)
            y += lh
        y += lh * 0.6

    # --- tableau des articles (3 variantes de colonnes) ---
    span = right - left
    heads = {"desc": rng.choice(DESC_HEADS), "qty": rng.choice(QTY_HEADS),
             "unit": f"{rng.choice(UNIT_HEADS)} ({euro})", "total": f"{rng.choice(LINE_HEADS)} ({euro})",
             "ref": rng.choice(["Réf.", "Code", "Référence"]), "vat": "TVA"}
    # (colonne, position x, alignée à droite ?)
    cols = {
        0: [("desc", left, False), ("qty", left + span * 0.5, True), ("unit", left + span * 0.75, True),
            ("total", right, True)],
        1: [("ref", left, False), ("desc", left + span * 0.14, False), ("qty", left + span * 0.6, True),
            ("unit", left + span * 0.76, True), ("total", right, True)],
        2: [("desc", left, False), ("unit", left + span * 0.52, True), ("qty", left + span * 0.64, True),
            ("vat", left + span * 0.76, True), ("total", right, True)],
    }[lay.col_variant]

    def overlaps() -> bool:
        spans_x = sorted((x - stringWidth(heads[k], bold, size) if ar else x,
                          x if ar else x + stringWidth(heads[k], bold, size)) for k, x, ar in cols)
        return any(a[1] + 4 > b[0] for a, b in zip(spans_x, spans_x[1:], strict=False))

    if overlaps():  # en-têtes trop longs pour la place : versions courtes
        heads.update(qty="Qté", unit=f"PU ({euro})", total=f"Total ({euro})", ref="Réf.")
    for key, x, ar in cols:
        wr.text(x, y, heads[key], bold, size, None, align_right=ar)
    c.line(left, H - (y + lh), right, H - (y + lh))
    y += lh * 1.4
    subtotal = Decimal(0)
    amt = lay.amount_style
    rate_txt = f"{rate}".replace(".", ",")
    for _ in range(rng.randint(1, 8)):
        qty = rng.choice([1, 1, 1, 2, 3, 4, 5, 10, 12, 20])
        unit = Decimal(rng.randint(150, 250000)) / 100
        line_total = (unit * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal += line_total
        cells = {"desc": (rng.choice(PRODUITS), "ITEM_DESC"), "qty": (str(qty), "ITEM_QTY"),
                 "unit": (fmt_amount(unit, amt), "ITEM_UNIT_PRICE"),
                 "total": (fmt_amount(line_total, amt), "ITEM_PRICE"),
                 "ref": (f"{rng.choice(['REF', 'ART', 'P'])}-{rng.randint(1, 9999):04d}", None),
                 "vat": (f"{rate_txt} %", None)}
        for key, x, ar in cols:
            text, field = cells[key]
            wr.text(x, y, text, regular, size, field, align_right=ar)
        y += lh
    c.line(left, H - (y + 2), right, H - (y + 2))
    y += lh

    # --- totaux ---
    tax = (subtotal * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = subtotal + tax
    totals = [
        (HT_LABELS[lay.ht_label], subtotal, "SUBTOTAL"),
        (f"{TVA_LABELS[lay.tva_label]} {rate_txt} %", tax, "TAX"),
        (TTC_LABELS[lay.ttc_label], total, "TOTAL"),
    ]
    for lab, amount, field in totals:
        is_total = field == "TOTAL"
        f = bold if is_total else regular
        wr.text(left + span * 0.62, y, lab, f, size, None, align_right=True)
        aw = stringWidth(euro, f, size)  # montant d'abord, puis la devise : ordre de lecture
        wr.text(right - aw - 4, y, fmt_amount(amount, lay.amount_style), f, size, field, align_right=True)
        wr.text(right, y, euro, f, size, "CURRENCY", align_right=True)
        y += lh

    # --- pied de page ---
    y = H - margin - lh * 3
    wr.text(left, y, f"IBAN : {fake.iban()}", regular, size - 1, None)
    wr.text(left, y + lh, rng.choice([
        "Pénalités de retard : 3 fois le taux d'intérêt légal.",
        "Indemnité forfaitaire pour frais de recouvrement : 40 €.",
        "Merci de votre confiance.",
    ]), regular, size - 1, None)

    c.showPage()
    c.save()

    # v9 : étiquettes transférées sur les mots relus par pdfplumber (même ordre qu'en production)
    written, inst = [], 0
    for w in wr.words:
        if w.label.startswith("B-"):
            inst += 1
        written.append(Written(w.text, w.bbox, w.label[2:] if w.label != "O" else None, inst))
    page = Page(number=1, width=W, height=H, words=[])
    relabel_page(page, written, parse_pdf(pdf_path).pages[0])
    doc = Document(id=doc_id, source="synthetic-fr", split=split_for_template(lay.template_id),
                   pages=[page])
    doc.fields = fields_from_labels(page)
    return doc
