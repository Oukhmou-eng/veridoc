"""Générateur de factures RÉALISTES (Maroc et France), annotées automatiquement.

Différences avec invoice_fr.py (v1 à v8) :
- deux profils : Maroc (MAD/DH, ICE, RC, IF, Patente, CNSS, RIB 24 chiffres, TVA 20/14/10/7 %, villes et
  adresses marocaines, « Arrêtée la présente facture à la somme de… ») et France (SIRET, TVA intracom.,
  IBAN) ;
- de vrais éléments graphiques : cadres, bandeaux colorés avec texte blanc, tableaux avec grille, lignes
  vides en bas du tableau, désignations longues sur plusieurs lignes, bloc totaux encadré,
  pied de page légal ;
- des pièges réalistes : réf. commande / devis / bon de livraison avec leurs dates, remise, montant en
  lettres, RIB, capital social, numéros de téléphone, pagination ;
- les étiquettes sont transférées sur les mots RELUS par pdfplumber (voir align.py) : le modèle s'entraîne
  sur exactement ce qu'il verra en production.

Chaque facture combine des « composants » (en-tête, bloc numéro/date, cadres parties, tableau, totaux,
conditions, pied de page) tirés parmi plusieurs variantes. La combinaison de variantes = le gabarit
(template_id) ; train / test sont séparés par gabarit.
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from types import SimpleNamespace

from faker import Faker
from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from veridoc.datasets.common import fields_from_labels
from veridoc.parsers.pdf_digital import parse_pdf
from veridoc.schema import Document, Page, normalize_bbox
from veridoc.synth.align import Written, relabel_page
from veridoc.synth.families import BUILDERS, LABELS, Spec, pick_family, q2

# ----------------------------------------------------------------------------------------------- données
FONTS = [("Helvetica", "Helvetica-Bold")] * 4 + [("Times-Roman", "Times-Bold"), ("Courier", "Courier-Bold")]
ACCENTS = ["#0f1b2d", "#1f3a5f", "#123c69", "#0b5345", "#7b241c", "#2c2c2c", "#4a235a", "#1b4f72", "#8a5a00"]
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

MA_PREFIX = [
    "Atlas",
    "Maghreb",
    "Sahara",
    "Anfa",
    "Oasis",
    "Rif",
    "Souss",
    "Tafilalet",
    "Al Amal",
    "Nour",
    "Andalous",
    "Zitoune",
    "Argane",
    "Majorelle",
    "Bouregreg",
    "Médina",
    "Tingis",
    "Volubilis",
    "Ifrane",
    "Atlantique",
    "Chaouia",
    "Doukkala",
    "Al Baraka",
    "Assafa",
    "Ennour",
    "Sebou",
    "Oum Rabii",
]
MA_ACTIVITY = [
    "Ingénierie & Conseil",
    "Consulting",
    "Trading",
    "Distribution",
    "Services",
    "Bâtiment",
    "Travaux Divers",
    "Informatique",
    "Logistique",
    "Industries",
    "Négoce",
    "Équipements",
    "Agro",
    "Import Export",
    "Solutions",
    "Technologies",
    "Froid Industriel",
    "Électricité",
    "Climatisation",
    "Matériaux",
    "Transport",
    "Nettoyage",
    "Bureautique",
    "Sécurité",
    "Études",
]
MA_LEGAL = ["SARL", "SARL", "SARL AU", "SA", "SNC", ""]
MA_NOMS = [
    "Benali",
    "El Amrani",
    "Bennani",
    "Tazi",
    "Alaoui",
    "Idrissi",
    "Chraibi",
    "Berrada",
    "Lahlou",
    "Ouazzani",
    "Benjelloun",
    "El Mansouri",
    "Ait Taleb",
    "Bouzid",
    "Naciri",
    "Sqalli",
    "Kettani",
    "El Ouafi",
    "Zniber",
    "Belkadi",
    "Haddad",
    "Amrani",
    "Cherkaoui",
    "Rami",
    "Fikri",
    "Essaidi",
]
MA_PRENOMS = [
    "Youssef",
    "Mohamed",
    "Fatima Zahra",
    "Khadija",
    "Omar",
    "Salma",
    "Hamza",
    "Imane",
    "Karim",
    "Nadia",
    "Rachid",
    "Sanaa",
    "Mehdi",
    "Hind",
    "Anas",
    "Meryem",
]
MA_RUES = [
    "Bd Mohammed V",
    "Bd Zerktouni",
    "Avenue Hassan II",
    "Rue Ibn Battouta",
    "Rue Moulay Youssef",
    "Bd d'Anfa",
    "Avenue des FAR",
    "Rue Ibn Sina",
    "Bd Abdelmoumen",
    "Rue Allal Ben Abdellah",
    "Avenue Mohammed VI",
    "Bd Al Massira",
    "Rue de Fès",
    "Avenue Annakhil",
    "Bd Ghandi",
    "Rue Tarik Ibn Ziad",
    "Bd de la Résistance",
    "Avenue Moulay Ismail",
]
MA_QUARTIERS = [
    "Quartier Maârif",
    "Quartier Gauthier",
    "Hay Riad",
    "Agdal",
    "Sidi Maârouf",
    "Ain Sebaâ",
    "Hay Hassani",
    "Quartier Racine",
    "Bourgogne",
    "Hay Mohammadi",
    "Belvédère",
    "Oasis",
]
MA_ZONES = [
    "Zone Industrielle Sapino",
    "Zone Industrielle Ain Sebaâ",
    "Zone Industrielle Sidi Bernoussi",
    "Parc Industriel Tit Mellil",
    "Zone Franche Ksar El Majaz",
    "Technopark",
    "Zone Industrielle Gzenaya",
]
MA_VILLES = [
    ("Casablanca", "20"),
    ("Rabat", "10"),
    ("Tanger", "90"),
    ("Marrakech", "40"),
    ("Fès", "30"),
    ("Agadir", "80"),
    ("Meknès", "50"),
    ("Kénitra", "14"),
    ("Oujda", "60"),
    ("Tétouan", "93"),
    ("El Jadida", "24"),
    ("Mohammedia", "28"),
    ("Nouaceur", "20"),
    ("Salé", "11"),
    ("Settat", "26"),
    ("Béni Mellal", "23"),
    ("Safi", "46"),
    ("Berrechid", "26"),
]
MA_BANQUES = [
    "Banque Populaire",
    "Attijariwafa bank",
    "BMCE Bank of Africa",
    "CIH Bank",
    "Crédit du Maroc",
    "Société Générale Maroc",
    "Crédit Agricole du Maroc",
    "BMCI",
    "Al Barid Bank",
    "CDG Capital",
]

PRESTATIONS = [
    "Étude et modélisation numérique (plan d'expériences DoE)",
    "Simulation thermique et optimisation des paramètres",
    "Rédaction du rapport technique et transfert de fichiers",
    "Assistance technique sur site",
    "Développement d'une application web de gestion des stocks",
    "Maintenance préventive trimestrielle",
    "Audit énergétique du bâtiment administratif",
    "Formation du personnel (3 jours, 12 participants)",
    "Mise en place du réseau informatique et câblage",
    "Installation et paramétrage du logiciel de paie",
    "Conception graphique : logo, charte et supports imprimés",
    "Hébergement et maintenance du site internet (12 mois)",
    "Contrôle technique des installations électriques",
    "Suivi de chantier et coordination des corps d'état",
    "Nettoyage des locaux - mois de novembre",
    "Gardiennage et surveillance (forfait mensuel)",
    "Traduction juridique français-arabe",
    "Étude géotechnique et sondages",
    "Accompagnement à la certification ISO 9001",
    "Main d'œuvre qualifiée",
    "Déplacement et frais de mission",
    "Transport Casablanca - Tanger (camion 20 T)",
    "Location de grue mobile avec chauffeur (journée)",
    "Diagnostic et réparation du groupe électrogène",
]
FOURNITURES = [
    "Ciment CPJ 45 - sac de 50 kg",
    "Rond à béton Ø12 (barre de 12 m)",
    "Carrelage grès cérame 60x60",
    "Peinture vinylique blanche 20 L",
    "Tube PVC Ø100 pression",
    "Câble électrique 3x2,5 mm²",
    "Disjoncteur 32 A",
    "Ordinateur portable 15 pouces, 16 Go RAM, SSD 512 Go",
    "Écran 24 pouces Full HD",
    "Imprimante laser A4",
    "Ramette papier A4 80 g",
    "Cartouche de toner noir",
    "Chaise de bureau ergonomique",
    "Climatiseur split 12000 BTU",
    "Huile d'olive extra vierge 5 L",
    "Farine de blé tendre (sac 25 kg)",
    "Gants de protection nitrile (boîte de 100)",
    "Casque de chantier",
    "Palette bois 120x80",
    "Pneu 315/80 R22.5",
    "Filtre à huile",
    "Licence logiciel comptable (1 an)",
    "Onduleur 1500 VA",
    "Switch réseau 24 ports",
    "Extincteur à poudre 6 kg",
    "Bidon d'eau minérale 5 L (pack de 4)",
]
ACT_PREFIX = [
    "Bureau d'Études",
    "Spécialiste en",
    "Distribution",
    "Intégration",
    "Votre partenaire en",
    "Opérateur",
    "Votre boutique en ligne",
    "Négoce de",
    "Société de",
    "Cabinet de conseil en",
    "Fournisseur de",
    "Expert en",
    "Installation et maintenance :",
    "Vente et services :",
]
ACT_DOMAINES = [
    "Réseaux",
    "Serveurs",
    "Électricité",
    "Eau",
    "Fibre Optique",
    "Mobile 5G",
    "Électronique",
    "Maison",
    "Lifestyle",
    "Audit Énergétique",
    "Simulation Numérique",
    "Équipements Professionnels",
    "Matériaux de construction",
    "Plomberie",
    "Climatisation",
    "Informatique",
    "Sécurité",
    "Logistique",
    "Transport",
    "Solutions Entreprises",
    "Fournitures de bureau",
    "Travaux publics",
    "Conseil",
    "Formation",
    "Énergie",
    "Assainissement",
    "Ingénierie",
    "Contrôle technique",
]
ACT_SUFFIXES = [
    "",
    "",
    "",
    " — Agréé par l'État",
    " — Depuis 1998",
    " — Certifié ISO 9001",
    " — Qualité & Proximité",
]


def tagline(rng: random.Random) -> str:
    """Slogan / activité sous le nom du fournisseur (v10.3). Toujours O : ce n'est ni le nom ni l'adresse."""
    if rng.random() < 0.15:
        return " & ".join(rng.sample(ACT_DOMAINES, 2)).upper()
    doms = rng.sample(ACT_DOMAINES, rng.randint(1, 4))
    body = doms[0] if len(doms) == 1 else ", ".join(doms[:-1]) + " & " + doms[-1]
    return f"{rng.choice(ACT_PREFIX)} {body}{rng.choice(ACT_SUFFIXES)}"


UNITES = ["U", "U", "Pce", "h", "J", "Forfait", "m²", "ml", "kg", "T", "Sac", "Lot", "Mois"]


def ma_company(rng: random.Random) -> str:
    k = rng.random()
    if k < 0.55:
        name = f"{rng.choice(MA_PREFIX)} {rng.choice(MA_ACTIVITY)}"
    elif k < 0.75:
        name = f"Société {rng.choice(MA_ACTIVITY)} {rng.choice(MA_PREFIX)}"
    elif k < 0.9:
        name = f"Ets {rng.choice(MA_NOMS)}"
    else:
        name = f"{rng.choice(MA_PREFIX)} {rng.choice(MA_PREFIX)} {rng.choice(['Group', 'Groupe', 'Holding'])}"
    legal = rng.choice(MA_LEGAL)
    return f"{name} {legal}".strip()


def ma_address(rng: random.Random) -> list[str]:
    ville, cp = rng.choice(MA_VILLES)
    postcode = f"{cp}{rng.randint(0, 9) * 10 + rng.choice([0, 0, 0, 50]):03d}"[:5]
    k = rng.random()
    if k < 0.35:
        l1 = f"{rng.randint(1, 350)}, {rng.choice(MA_RUES)}"
        lines = [l1, rng.choice(MA_QUARTIERS)] if rng.random() < 0.5 else [l1]
    elif k < 0.6:
        lines = [f"Lot {rng.randint(1, 120)}, {rng.choice(MA_ZONES)}"]
    elif k < 0.8:
        lines = [
            f"Résidence {rng.choice(['Al Fath', 'Les Jardins', 'Nakhil', 'Ryad', 'Al Andalous'])}, "
            f"Imm. {rng.randint(1, 40)}, Appt {rng.randint(1, 30)}",
            rng.choice(MA_RUES),
        ]
    else:
        lines = [f"Angle {rng.choice(MA_RUES)} et {rng.choice(MA_RUES)}", f"{rng.randint(1, 9)}e étage"]
    lines.append(f"{postcode} {ville}" + (" - Maroc" if rng.random() < 0.3 else ""))
    return lines


def digits(rng: random.Random, n: int) -> str:
    return "".join(str(rng.randint(0, 9)) for _ in range(n))


# ---------------------------------------------------------------------------------- nombres en lettres
_U = [
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
]
_T = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante"}


def _lt100(n: int) -> str:
    if n <= 16:
        return _U[n]
    if n < 20:
        return "dix-" + _U[n - 10]
    if n < 70:
        t, u = divmod(n, 10)
        return _T[t * 10] + ("" if u == 0 else (" et un" if u == 1 else "-" + _U[u]))
    if n < 80:
        return "soixante" + (" et onze" if n == 71 else "-" + _lt100(n - 60))
    return "quatre-vingts" if n == 80 else "quatre-vingt-" + _lt100(n - 80)


def _lt1000(n: int, before_mille: bool = False) -> str:
    c, r = divmod(n, 100)
    if c == 0:
        return _lt100(r)
    # « deux cents » mais « deux cent mille » (cent invariable devant mille)
    head = "cent" if c == 1 else _U[c] + " cent" + ("s" if r == 0 and not before_mille else "")
    return head if r == 0 else f"{head} {_lt100(r)}"


def en_lettres(n: int) -> str:
    """Entier en toutes lettres (français) : 20400 -> « vingt mille quatre cents »."""
    if n == 0:
        return "zéro"
    parts = []
    for value, name in ((1_000_000_000, "milliard"), (1_000_000, "million"), (1000, "mille")):
        q, n = divmod(n, value)
        if q:
            if name == "mille":
                parts.append("mille" if q == 1 else f"{_lt1000(q, before_mille=True)} mille")
            else:
                parts.append(f"{_lt1000(q)} {name}{'s' if q > 1 else ''}")
    if n:
        parts.append(_lt1000(n))
    return " ".join(parts)


# ------------------------------------------------------------------------------------------- formats
def fmt_amount(x: Decimal, style: int) -> str:
    """0 = 1 234,56 · 1 = 1234,56 · 2 = 1.234,56 · 3 = 1 234.56 · 4 = 1,234.56"""
    s = f"{x.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}"  # 1,234.56
    if style == 0:
        return s.replace(",", " ").replace(".", ",")
    if style == 1:
        return s.replace(",", "").replace(".", ",")
    if style == 2:
        return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    if style == 3:
        return s.replace(",", " ")
    return s


def fmt_date(d: date, style: int) -> str:
    return [
        d.strftime("%d/%m/%Y"),
        d.strftime("%d-%m-%Y"),
        f"{d.day} {MOIS[d.month - 1]} {d.year}",
        d.strftime("%d.%m.%Y"),
        d.strftime("%d/%m/%y"),
    ][style]


def fmt_qty(q: Decimal) -> str:
    return str(int(q)) if q == q.to_integral() else f"{q:.2f}".replace(".", ",")


# --------------------------------------------------------------------------------------------- écriture
class Pen:
    """Écrit du texte (repère haut-gauche, en points) et retient champ + occurrence de chaque mot."""

    def __init__(self, c: Canvas, w: float, h: float):
        self.c, self.w, self.h = c, w, h
        self.written: list[Written] = []
        self._inst = 0

    def new_inst(self) -> int:
        self._inst += 1
        return self._inst

    def text(
        self,
        x: float,
        y: float,
        text: str,
        font: str,
        size: float,
        field: str | None = None,
        align: str = "left",
        color: Color | None = None,
        inst: int | None = None,
    ) -> float:
        tw = stringWidth(text, font, size)
        x0 = {"left": x, "right": x - tw, "center": x - tw / 2}[align]
        self.c.setFillColor(color or HexColor("#111111"))
        self.c.setFont(font, size)
        self.c.drawString(x0, self.h - y - size * 0.8, text)
        if field and inst is None:
            inst = self.new_inst()
        cursor, space = x0, stringWidth(" ", font, size)
        for tok in text.split(" "):
            if tok:
                w = stringWidth(tok, font, size)
                self.written.append(
                    Written(
                        tok, normalize_bbox(cursor, y, cursor + w, y + size, self.w, self.h), field, inst or 0
                    )
                )
                cursor += w
            cursor += space
        return tw

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        stroke: Color | None = None,
        fill: Color | None = None,
        lw: float = 0.6,
    ) -> None:
        self.c.setLineWidth(lw)
        if stroke is not None:
            self.c.setStrokeColor(stroke)
        if fill is not None:
            self.c.setFillColor(fill)
        self.c.rect(x, self.h - y - h, w, h, stroke=int(stroke is not None), fill=int(fill is not None))

    def hline(self, x0: float, x1: float, y: float, color: Color, lw: float = 0.6) -> None:
        self.c.setStrokeColor(color)
        self.c.setLineWidth(lw)
        self.c.line(x0, self.h - y, x1, self.h - y)

    def vline(self, x: float, y0: float, y1: float, color: Color, lw: float = 0.5) -> None:
        self.c.setStrokeColor(color)
        self.c.setLineWidth(lw)
        self.c.line(x, self.h - y0, x, self.h - y1)


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split(" "):
        test = f"{cur} {word}".strip()
        if stringWidth(test, font, size) <= width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    return lines + [cur] if cur else lines


# ------------------------------------------------------------------------------------------- modèle
@dataclass
class Party:
    name: str
    address: list[str]
    ids: list[str]  # ICE, RC… ou SIRET, TVA intracom.
    contact: list[str]


@dataclass
class Item:
    desc: str
    qty: Decimal
    unit: str
    price: Decimal
    ref: str

    @property
    def total(self) -> Decimal:
        return (self.qty * self.price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Style:
    profile: str  # "MA" ou "FR"
    # en-tête : 0 titre à droite + logo, 1 titre à gauche + filet, 2 bandeau coloré, 3 fournisseur centré
    header: int
    meta: int  # 0 grille encadrée 2x2, 1 liste à droite, 2 tableau à en-tête, 3 une ligne « N° … du … »
    parties: int  # 0 deux cadres côte à côte, 1 client seul encadré à droite, 2 sans cadre
    table: int  # 0 en-tête sombre + grille, 1 en-tête gris + filets, 2 grille complète, 3 sans traits
    family: str  # type de facture (voir families.py) : standard, utility, telecom, ecommerce, fees
    totals: int  # 0 cadre + dernière ligne sombre, 1 lignes simples alignées, 2 tableau HT/TVA/TTC horizontal
    font: int
    accent: str
    amount_style: int
    date_style: int
    cur_in_cells: bool  # « 3 500,00 MAD » dans chaque case, ou devise dans l'en-tête de colonne
    empty_rows: int
    words_total: bool  # « Arrêtée la présente facture à la somme de… »
    extras: list[str] = field(default_factory=list)

    @property
    def template_id(self) -> str:
        parts = (self.profile, self.family, self.header, self.meta, self.parties, self.table, self.totals)
        key = "-".join(map(str, parts))
        return hashlib.sha1(key.encode()).hexdigest()[:8]


def random_style(rng: random.Random) -> Style:
    family = pick_family(rng)
    profile = "MA" if family != "standard" or rng.random() < 0.65 else "FR"  # familles v10 : Maroc
    return Style(
        profile=profile,
        header=rng.randrange(4),
        meta=rng.randrange(4),
        parties=rng.randrange(3),
        table=rng.randrange(4),
        family=family,
        totals=rng.randrange(4),
        font=rng.randrange(len(FONTS)),
        accent=rng.choice(ACCENTS),
        amount_style=rng.choice([0, 0, 0, 1, 2, 3, 4] if profile == "MA" else [0, 0, 1, 2]),
        date_style=rng.choice([0, 0, 1, 2, 3, 4]),
        cur_in_cells=rng.random() < 0.45,
        empty_rows=rng.choice([0, 0, 1, 2, 3, 4]),
        words_total=profile == "MA" and rng.random() < 0.5,
        extras=rng.sample(["commande", "devis", "bl", "objet", "client_code"], rng.randint(0, 3)),
    )


def split_for_template(template_id: str, test_share: float = 0.2) -> str:
    return "test" if int(template_id, 16) % 100 < test_share * 100 else "train"


# ------------------------------------------------------------------------------------------ génération
def generate_invoice(seed: int, out_dir: str | Path) -> Document:
    rng = random.Random(seed)
    st = random_style(rng)
    fake = Faker("fr_FR")
    fake.seed_instance(seed)
    reg, bold = FONTS[st.font]
    size = rng.choice([8, 8.5, 9, 9.5])
    W, H = A4
    M = rng.uniform(34, 56)
    L, R = M, W - M
    accent = HexColor(st.accent)
    grey = HexColor(rng.choice(["#c9ced6", "#d5d9df", "#b8bec8"]))
    light = HexColor(rng.choice(["#f4f6f8", "#eef1f5", "#f7f7f7"]))
    muted = HexColor("#555b66")
    lh = size * 1.5

    # ---- valeurs ----
    if st.profile == "MA":
        cur = rng.choice(["MAD", "MAD", "DH", "Dhs", "DHS"])
        rate = rng.choice([Decimal(20)] * 6 + [Decimal(14), Decimal(10), Decimal(7)])

        def party() -> Party:
            ids = [f"ICE : {digits(rng, 15)}"]
            if rng.random() < 0.6:
                ids.append(f"RC : {rng.randint(10000, 699999)}")
            if rng.random() < 0.5:
                ids.append(f"IF : {digits(rng, 8)}")
            contact = [f"Tél : +212 5 {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)}"]
            if rng.random() < 0.6:
                contact.append(
                    f"E-mail : {rng.choice(['contact', 'compta', 'achats', 'info'])}@"
                    f"{rng.choice(MA_PREFIX).lower().replace(' ', '')}{rng.choice(['', '-sarl', 'group'])}.ma"
                )
            return Party(ma_company(rng), ma_address(rng), ids, contact)
    else:
        cur = rng.choice(["€", "€", "EUR"])
        rate = rng.choice([Decimal(20)] * 6 + [Decimal(10), Decimal("5.5")])

        def party() -> Party:
            name = fake.company()
            if rng.random() < 0.6 and not name.endswith(
                (" SA", " SARL", " SAS", " EURL", " S.A.", " S.A.R.L.")
            ):
                name += rng.choice([" SARL", " SAS", " SA", " EURL"])
            ids = [f"SIRET : {fake.siret()}"]
            if rng.random() < 0.6:
                ids.append(f"TVA intracom. : FR{rng.randint(10, 99)}{fake.siren().replace(' ', '')}")
            contact = [f"Tél : {fake.phone_number()}"]
            if rng.random() < 0.5:
                contact.append(f"E-mail : {fake.company_email()}")
            return Party(name, [fake.street_address(), f"{fake.postcode()} {fake.city()}"], ids, contact)

    vendor, client = party(), party()
    if rng.random() < 0.08:  # v18 : petit commerçant, artisan : le fournisseur n'est qu'un nom (« Mathieu »)
        vendor.name = rng.choice(MA_NOMS) if st.profile == "MA" else fake.last_name()
    year = rng.randint(2022, 2027)
    inv_num = rng.choice(
        ["FAC-{y}-{n:04d}", "F{y}{n:05d}", "{n:03d}/{y}", "FA{yy}{n:04d}", "N° {n:05d}", "INV-{y}-{n:03d}"]
    ).format(y=year, yy=str(year)[2:], n=rng.randint(1, 9999))
    inv_num = inv_num.removeprefix("N° ")
    d = date(year, 1, 1) + timedelta(days=rng.randrange(365))
    due_days = rng.choice([None, 0, 15, 30, 30, 45, 60, 90])
    due = d + timedelta(days=due_days) if due_days is not None else None
    ctx = SimpleNamespace(  # ce dont les familles ont besoin
        amount_style=st.amount_style,
        rate=rate,
        d=d,
        city=rng.choice(MA_VILLES)[0],
        surname=rng.choice(MA_NOMS),
        prefix=rng.choice(MA_PREFIX),
        amount=lambda x: fmt_amount(x, st.amount_style),
        digits=lambda n: digits(rng, n),
        fmt_date=lambda x: fmt_date(x, st.date_style),
    )
    spec: Spec = BUILDERS[st.family](rng, ctx)
    txt = LABELS[spec.lang]
    if spec.vendor_name:
        vendor.name = spec.vendor_name
    if spec.customer_person:
        civ = rng.choice(["M.", "Mme", "Mlle", "Monsieur", "Madame"])
        client.name = f"{civ} {rng.choice(MA_PRENOMS)} {rng.choice(MA_NOMS)}"
        client.ids = [f"N° client : {digits(rng, 8)}"] if rng.random() < 0.5 else []
    discount = spec.discount[1] if spec.discount else None
    # v10.1 : souvent (factures d'énergie, télécom…) l'adresse du fournisseur n'est QUE dans le pied de page
    vendor_addr_full = list(vendor.address)
    addr_in_footer = rng.random() < (0.4 if st.family != "standard" else 0.15)
    if addr_in_footer:
        vendor.address = []
    elif rng.random() < 0.2:
        addr_in_footer = True  # aussi répétée en bas (étiquetée aux deux endroits)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc_id = f"synth-pro-{st.template_id}-{seed}"
    pdf_path = out_dir / f"{doc_id}.pdf"
    c = Canvas(str(pdf_path), pagesize=A4)
    pen = Pen(c, W, H)

    def amount(x: Decimal) -> str:
        return fmt_amount(x, st.amount_style)

    # ---- en-tête ----
    y = M
    title = rng.choice(spec.titles)
    tsize = size + rng.choice([8, 10, 12])

    def vendor_block(x: float, y: float, align: str = "left", big: bool = True, max_w: float = 1e9) -> float:
        """Nom + adresse + contact du fournisseur ; max_w = largeur disponible (on réduit / on coupe)."""
        vs = size + (3 if big else 1)
        while vs > size and stringWidth(vendor.name, bold, vs) > max_w:
            vs -= 0.5
        name_inst = pen.new_inst()
        words = vendor.name.split()
        gap = rng.uniform(6, 40)
        if (
            big
            and len(words) >= 2
            and align in ("left", "center")
            and rng.random() < 0.35
            and stringWidth(vendor.name, bold, vs) + gap < max_w
        ):
            # v10.3 : nom « logo » en deux styles (« MaghrebSys   IT Solutions ») : deux morceaux, même nom
            k = rng.randint(1, len(words) - 1)
            a, b = " ".join(words[:k]), " ".join(words[k:])
            fb = rng.choice([bold, reg])
            wa, wb = stringWidth(a, bold, vs), stringWidth(b, fb, vs)
            x0 = x if align == "left" else x - (wa + gap + wb) / 2
            pen.text(x0, y, a, bold, vs, "VENDOR_NAME", color=accent, inst=name_inst)
            pen.text(x0 + wa + gap, y, b, fb, vs, "VENDOR_NAME", color=muted, inst=name_inst)
            y += lh * 1.35
        else:
            for part in wrap(vendor.name, bold, vs, max_w)[:2]:
                pen.text(x, y, part, bold, vs, "VENDOR_NAME", align=align, inst=name_inst)
                y += lh * (1.35 if big else 1.15)
        if big and rng.random() < 0.45:
            for part in wrap(tagline(rng), reg, size, max_w)[:2]:
                pen.text(x, y, part, reg, size, None, align=align, color=muted)
                y += lh
        inst = pen.new_inst()
        for line in vendor.address:
            for part in wrap(line, reg, size, max_w):
                pen.text(x, y, part, reg, size, "VENDOR_ADDRESS", align=align, inst=inst)
                y += lh
        for line in vendor.contact[: rng.randint(0, len(vendor.contact))]:
            pen.text(x, y, line, reg, size - 0.5, None, align=align, color=muted)
            y += lh
        return y

    if st.header == 0:  # logo + fournisseur à gauche, titre à droite
        box = rng.uniform(34, 48)
        pen.rect(L, y, box, box, fill=accent)
        initials = "".join(w[0] for w in vendor.name.split()[:2]).upper()
        pen.text(L + box / 2, y + box / 2 - 6, initials, bold, 12, None, align="center", color=white)
        pen.text(R, y + 2, title, bold, tsize, None, align="right", color=accent)
        # place à gauche du titre (et du bloc numéro / dates s'il est à droite)
        room = (
            R
            - (L + box + 10)
            - max(stringWidth(title, bold, tsize), (R - L) * (0.42 if st.meta == 1 else 0))
            - 20
        )
        y = vendor_block(L + box + 10, y, max_w=room)
        y = max(y, M + box) + lh
    elif st.header == 1:  # titre en haut à gauche + sous-titre + filet ; le fournisseur viendra dans un cadre
        pen.text(L, y, title, bold, tsize + 4, None)
        y += tsize + 10
        if rng.random() < 0.6:
            pen.text(
                L,
                y,
                rng.choice(
                    [
                        "Document de facturation et de règlement",
                        "Original",
                        "Facture originale",
                        "Prestation de services",
                        "Vente de marchandises",
                    ]
                ),
                reg,
                size + 1,
                None,
                color=muted,
            )
            y += lh * 1.2
        pen.hline(L, R, y + 4, accent, lw=1.6)
        y += lh * 1.6
    elif st.header == 2:  # bandeau coloré pleine largeur, texte blanc
        band = rng.uniform(46, 62)
        pen.rect(0, 0, W, band + M * 0.5, fill=accent)
        room = R - L - stringWidth(title, bold, tsize) - 30
        vsize = size + 5
        while vsize > size + 1 and stringWidth(vendor.name, bold, vsize) > room:
            vsize -= 1  # nom long : plus petit, puis sur deux lignes, pour ne pas chevaucher le titre
        parts = wrap(vendor.name, bold, vsize, room)[:2]
        inst = pen.new_inst()
        for j, part in enumerate(parts):
            pen.text(
                L,
                M * 0.5 + band / 2 - 10 - (len(parts) - 1) * vsize * 0.6 + j * vsize * 1.2,
                part,
                bold,
                vsize,
                "VENDOR_NAME",
                color=white,
                inst=inst,
            )
        pen.text(R, M * 0.5 + band / 2 - 10, title, bold, tsize, None, align="right", color=white)
        y = band + M * 0.5 + lh
        if rng.random() < 0.4:
            pen.text(L, y, tagline(rng)[:110], reg, size, None, color=muted)
            y += lh
        if vendor.address:
            pen.text(L, y, ", ".join(vendor.address), reg, size, "VENDOR_ADDRESS")
            y += lh
        if vendor.contact:
            pen.text(L, y, "  |  ".join(vendor.contact), reg, size - 0.5, None, color=muted)
            y += lh
        y += lh * 0.6
    else:  # fournisseur centré
        y = vendor_block(W / 2, y, align="center", max_w=(R - L) * 0.8)
        pen.hline(L, R, y + 2, grey)
        y += lh
        pen.text(W / 2, y, title, bold, tsize, None, align="center", color=accent)
        y += tsize + lh * 0.6
    vendor_in_header = st.header in (0, 2, 3)

    # ---- bloc numéro / dates ----
    num_lab, date_lab, due_lab = rng.choice(txt["num"]), rng.choice(txt["date"]), rng.choice(txt["due"])
    meta = [(num_lab, inv_num, "INVOICE_NUMBER"), (date_lab, fmt_date(d, st.date_style), "DATE")]
    if due:
        meta.append((due_lab, fmt_date(due, st.date_style), "DUE_DATE"))
    distract = list(spec.meta_extra)
    rng.shuffle(distract)
    distract = distract[: rng.randint(min(1, len(distract)), len(distract))]
    other = d - timedelta(days=rng.randint(2, 40))
    for e in st.extras:
        if e == "commande":
            distract.append(("Réf. commande", f"BC-{year}-{digits(rng, 3)}"))
        elif e == "devis":
            distract.append(("Devis", f"DEV-{year}-{digits(rng, 3)}"))
        elif e == "bl":
            distract.append(("Bon de livraison", f"BL{digits(rng, 5)} du {fmt_date(other, st.date_style)}"))
        elif e == "client_code":
            distract.append(("Code client", f"CL{digits(rng, 4)}"))
    sep = rng.choice([" :", " :", ""])

    if st.meta == 0:  # grille encadrée, 2 colonnes
        cells = meta + distract
        half = (R - L) / 2
        # valeur trop longue pour la case : sur plusieurs lignes (et la rangée s'agrandit)
        parts = [
            wrap(val, reg, size, half - 25 - stringWidth(lab + sep, bold, size)) for lab, val, *f in cells
        ]
        heights = [lh * (0.9 + max(len(p) for p in parts[r : r + 2])) for r in range(0, len(cells), 2)]
        top = y
        pen.rect(L, y, R - L, sum(heights), stroke=grey)
        pen.vline((L + R) / 2, y, y + sum(heights), grey)
        for r, rh in enumerate(heights):
            if r:
                pen.hline(L, R, y, grey)
            for i in (2 * r, 2 * r + 1):
                if i >= len(cells):
                    continue
                lab, val, *f = cells[i]
                cx = L + 10 + (i % 2) * half
                cy = y + (rh - lh * (len(parts[i]) - 1) - size) / 2
                lw = pen.text(cx, cy, lab + sep, bold, size, None)
                inst = pen.new_inst() if f else None
                for j, part in enumerate(parts[i]):
                    pen.text(cx + lw + 5, cy + j * lh, part, reg, size, f[0] if f else None, inst=inst)
            y += rh
        y = top + sum(heights) + lh
    elif st.meta == 1:  # liste alignée à droite (sous l'en-tête)
        my = y if not vendor_in_header or st.header == 2 else M + 4 + tsize + 6
        if st.header == 0:
            my = M + tsize + 12
        vx = R
        for lab, val, *f in meta + [x for x in distract if len(x[0]) + len(x[1]) < 32]:
            vw = stringWidth(val, reg, size)
            pen.text(vx - vw - 6, my, lab + sep, bold, size, None, align="right")
            pen.text(vx, my, val, reg, size, f[0] if f else None, align="right")
            my += lh
        y = max(y, my) + lh * 0.6
    elif st.meta == 2:  # petit tableau : en-têtes puis valeurs
        cells = meta + distract[:2]
        cw = (R - L) / len(cells)
        heads = [wrap(lab, bold, size - 0.5, cw - 12)[:2] for lab, *_ in cells]
        vals = [wrap(val, reg, size, cw - 12) for _l, val, *_ in cells]
        hh, vh = lh * (0.6 + max(map(len, heads))), lh * (0.7 + max(map(len, vals)))
        pen.rect(L, y, R - L, hh, fill=light, stroke=grey)
        pen.rect(L, y + hh, R - L, vh, stroke=grey)
        for i, (_lab, _val, *f) in enumerate(cells):
            for j, part in enumerate(heads[i]):
                pen.text(L + i * cw + 6, y + lh * 0.3 + j * lh, part, bold, size - 0.5, None)
            inst = pen.new_inst() if f else None
            for j, part in enumerate(vals[i]):
                pen.text(
                    L + i * cw + 6,
                    y + hh + lh * 0.35 + j * lh,
                    part,
                    reg,
                    size,
                    f[0] if f else None,
                    inst=inst,
                )
            if i:
                pen.vline(L + i * cw, y, y + hh + vh, grey)
        y += hh + vh + lh
    elif rng.random() < 0.5:  # une ligne : « Facture N° X du 12/03/2026 »
        lw = pen.text(L, y, rng.choice(["Facture N°", "N°", "Facture n°"]), bold, size + 2, None)
        lw += pen.text(L + lw + 5, y, inv_num, bold, size + 2, "INVOICE_NUMBER") + 5
        lw += pen.text(L + lw + 5, y, "du", reg, size + 2, None) + 5
        pen.text(L + lw + 5, y, fmt_date(d, st.date_style), reg, size + 2, "DATE")
        y += lh * 1.4
    else:  # v17 : une phrase : « Numéro F2023-0042, établie le 24 avril 2023 » (date souvent en lettres)
        fs = size + rng.choice([0, 1, 2])
        ds = 2 if rng.random() < 0.6 else st.date_style
        lw = pen.text(L, y, rng.choice(["Numéro", "Facture numéro", "Facture n°", "N°"]), reg, fs, None) + 5
        lw += pen.text(L + lw, y, inv_num, rng.choice([reg, bold]), fs, "INVOICE_NUMBER")
        lw += pen.text(L + lw, y, ",", reg, fs, None) + 5
        verb = rng.choice(["établie le", "émise le", "en date du", "datée du", "du"])
        lw += pen.text(L + lw, y, verb, reg, fs, None) + 5
        pen.text(L + lw, y, fmt_date(d, ds), reg, fs, "DATE")
        y += lh * 1.5
        extra = [(due_lab, fmt_date(due, st.date_style), "DUE_DATE")] if due else []
        for lab, val, *f in extra + distract:
            lw = pen.text(L, y, lab + sep, reg, size, None)
            pen.text(L + lw + 5, y, val, reg, size, f[0] if f else None)
            y += lh
        y += lh * 0.5

    # ---- parties ----
    def party_lines(p: Party, who: str) -> list[tuple[str, str | None, str, int | None]]:
        inst = pen.new_inst()
        out = [(p.name, who + "_NAME", bold, None)]
        out += [(a, who + "_ADDRESS", reg, inst) for a in p.address]
        keep_ids = p.ids[: rng.randint(min(1, len(p.ids)), len(p.ids))]
        if rng.random() < 0.5:
            out += [(c_, None, reg, None) for c_ in p.contact]
        out += [(i, None, reg, None) for i in keep_ids]
        return out

    v_head, c_head = rng.choice(txt["vendor"]), rng.choice(txt["customer"])
    if spec.customer_person and rng.random() < 0.5:
        c_head = rng.choice(["Titulaire du contrat :", "Abonné :", "Client :", "Adresse de facturation :"])

    def box_rows(lines, width: float) -> list[tuple[str, str | None, str, int | None]]:
        """Coupe chaque ligne trop longue ; un même champ garde son numéro d'occurrence."""
        out = []
        for t, f, font, inst in lines:
            if f and inst is None:
                inst = pen.new_inst()
            out += [(part, f, font, inst) for part in wrap(t, font, size, width)]
        return out

    def draw_box(x: float, top: float, bw: float, bh: float, head: str, rows, frame: bool) -> None:
        if frame:
            pen.rect(x, top, bw, bh, stroke=grey, fill=light if rng.random() < 0.5 else None)
        if head:
            pen.text(x + 10, top + lh * 0.5, head, bold, size - 1, None, color=muted)
        for k, (t, f, font, inst) in enumerate(rows):
            pen.text(x + 10, top + lh * (1.6 + k), t, font, size, f, inst=inst)

    boxes = []
    if not vendor_in_header or rng.random() < 0.3:
        # v10.1 : le nom peut être en en-tête ET dans le cadre « Fournisseur » : les deux sont VENDOR_NAME
        boxes.append((v_head, party_lines(vendor, "VENDOR")))
    else:
        if rng.random() < 0.7:  # identifiants fiscaux du fournisseur sous l'en-tête (pièges numériques)
            pen.text(L, y - lh * 0.6, "  ".join(vendor.ids), reg, size - 1, None, color=muted)
            y += lh * 0.6
        if (
            spec.meta_extra and rng.random() < 0.4
        ):  # cadre « Références » (n° de police, période…) : que des O
            info = [(f"{lab_} : {val_}", None, reg, None) for lab_, val_ in spec.meta_extra]
            boxes.append((rng.choice(["Références techniques :", "Informations :", "Votre contrat :"]), info))
    boxes.append((c_head, party_lines(client, "CUSTOMER")))
    if len(boxes) == 2 and rng.random() < 0.45:
        boxes.reverse()  # v10.1 : le client n'est pas toujours à droite
    frame = st.parties != 2
    vi = next((k for k, (h_, _l) in enumerate(boxes) if h_ == v_head), None)
    if len(boxes) == 2 and vi is not None and rng.random() < 0.45:
        # v17/v18 : fournisseur SANS titre, client sous « Adressée à » (seul titre du bloc). Le fournisseur
        # est souvent à droite, aligné à droite, et pas à la même hauteur : l'OCR lit alors « Adressée à »
        # et le nom du fournisseur sur la même ligne, le modèle doit les séparer par leur position.
        bw = (R - L) / 2
        v_rows, c_rows = box_rows(boxes[vi][1], bw - 20), box_rows(boxes[1 - vi][1], bw - 20)
        v_right = rng.random() < 0.65
        v_align = "right" if v_right and rng.random() < 0.6 else "left"
        v_x = (R - 10 if v_align == "right" else L + bw + 10) if v_right else L + 10
        c_x = L + bw + 10 if not v_right else L + 10
        c_head2 = rng.choice(
            ["Adressée à", "Facturée à", "Destinataire", "Client", "Facturé à :", "Client :"]
        )
        c_top = y + lh * 0.9
        pen.text(c_x, c_top, c_head2, rng.choice([bold, reg]), size - rng.choice([0, 1]), None, color=muted)
        for k, (t, f, font, inst) in enumerate(c_rows):
            pen.text(c_x, c_top + lh * (1.15 + k), t, font, size, f, inst=inst)
        v_top = c_top + rng.choice([0.0, 0.0, -0.35, 0.35, 1.15]) * lh
        for k, (t, f, font, inst) in enumerate(v_rows):
            pen.text(v_x, v_top + lh * k, t, font, size, f, align=v_align, inst=inst)
        y = max(c_top + lh * (1.15 + len(c_rows)), v_top + lh * len(v_rows)) + lh
        boxes = []
    if not boxes:
        pass
    elif len(boxes) == 2:
        bw = (R - L) / 2
        rows = [box_rows(lines, bw - 20) for _h, lines in boxes]
        bh = lh * (max(map(len, rows)) + 1.6)
        for (head, _l), r, x in zip(boxes, rows, (L, L + bw), strict=True):
            draw_box(x, y, bw, bh, head, r, frame)
        y += bh + lh
    elif rng.random() < 0.3:  # client seul sur toute la largeur : « Client : Nom — adresse »
        name_f = [ln for ln in boxes[0][1] if ln[1] == "CUSTOMER_NAME"]
        addr_f = [ln for ln in boxes[0][1] if ln[1] == "CUSTOMER_ADDRESS"]
        x = L + 10
        top = y
        lw = pen.text(x, y + lh * 0.6, c_head.rstrip(" :") + " :", bold, size, None) + 5
        xx = x + lw
        cur_y = y + lh * 0.6
        a_inst = pen.new_inst()
        for t, f, font, inst in (
            name_f + [("—", None, reg, None)] + [(ln[0], ln[1], reg, a_inst) for ln in addr_f]
        ):
            if f and inst is None:
                inst = pen.new_inst()  # tous les mots du nom = une seule occurrence
            for tok in t.split(" "):
                tw = stringWidth(tok, font, size)
                if xx + tw > R - 10:
                    xx, cur_y = x, cur_y + lh
                pen.text(xx, cur_y, tok, font, size, f, inst=inst)
                xx += tw + 5
        y = cur_y + lh * 1.6
        if frame:
            pen.rect(L, top, R - L, y - top - lh * 0.4, stroke=grey, fill=None)
        y += lh * 0.4
    else:  # client seul, à droite ou à gauche
        head, lines = boxes[0]
        bw = (R - L) * rng.choice([0.4, 0.45, 0.5])
        x = R - bw if rng.random() < 0.7 else L
        r = box_rows(lines, bw - 20)
        bh = lh * (len(r) + 1.6)
        draw_box(x, y, bw, bh, head, r, st.parties == 1)
        y += bh + lh

    if "objet" in st.extras:
        lw = pen.text(L, y, "Objet :", bold, size, None)
        pen.text(
            L + lw + 5,
            y,
            rng.choice(
                [
                    "Prestations du mois",
                    "Travaux d'aménagement",
                    "Fourniture de matériel",
                    f"Marché n° {digits(rng, 2)}/{year}",
                    "Contrat de maintenance",
                ]
            ),
            reg,
            size,
            None,
        )
        y += lh * 1.5

    # ---- tableau des articles (colonnes et lignes fournies par la famille) ----
    cur_head = "" if st.cur_in_cells else f" ({cur})"
    span = R - L
    # v10.1 : largeur de la colonne désignation variable (plus étroite = plus de désignations sur 2-3 lignes)
    widths = [b_ - a_ for _k, _h, a_, b_, _al in spec.columns]
    di = next(i for i, c_ in enumerate(spec.columns) if c_[0] == "desc")
    new_d = min(0.7, widths[di] * rng.choice([0.7, 0.8, 0.9, 1.0, 1.0, 1.1]))
    scale_o = (1 - new_d) / max(1e-6, 1 - widths[di])
    widths = [new_d if i == di else w_ * scale_o for i, w_ in enumerate(widths)]
    edges = [0.0]
    for w_ in widths:
        edges.append(edges[-1] + w_)
    cols = [
        (
            k,
            head + (cur_head if k in ("unit", "total") and head else ""),
            L + edges[i] * span,
            L + edges[i + 1] * span,
            al,
        )
        for i, (k, head, _a, _b, al) in enumerate(spec.columns)
    ]
    valign_top = rng.random() < 0.35  # montants alignés en haut de la rangée, ou centrés
    hsize = size - (0.5 if len(cols) > 4 else 0)
    short = {"unit": "PU", "total": "Total", "qty": "Qté", "ref": "Réf.", "u": "U"}
    for i, (k, head, a, b, al) in enumerate(cols):  # en-tête trop large -> sans devise, abrégé, puis 2 lignes
        for cand in (head, head.replace(cur_head, "") if cur_head else head, short.get(k, head)):
            if stringWidth(cand, bold, hsize) < (b - a) - 10:
                cols[i] = (k, cand, a, b, al)
                break
        else:
            cols[i] = (k, short.get(k, head), a, b, al)
    head_lines = {k: wrap(h, bold, hsize, b - a - 10)[:2] for k, h, a, b, al in cols}
    nh = max(len(v) for v in head_lines.values())
    th = lh * (1.7 if nh == 1 else 2.5)
    head_fill, head_color = {0: (accent, white), 1: (light, None), 2: (light, None), 3: (None, None)}[
        st.table
    ]
    if head_fill is not None:
        pen.rect(L, y, span, th, fill=head_fill, stroke=grey if st.table == 2 else None)
    for k, _h, a, b, al in cols:
        x = a + 8 if al == "left" else b - 8 if al == "right" else (a + b) / 2
        for j, part in enumerate(head_lines[k]):
            pen.text(
                x,
                y + (th - hsize * len(head_lines[k]) * 1.25) / 2 + j * hsize * 1.25,
                part,
                bold,
                hsize,
                None,
                align=al,
                color=head_color,
            )
    if st.table == 3:
        pen.hline(L, R, y + th, HexColor("#222222"), lw=1)
    table_top = y
    y += th

    n_post = len(spec.post_rows)
    bottom_reserved = lh * (
        12 + (2 if st.words_total else 0) + (2 if discount else 0) + 1.5 * n_post + len(spec.payment)
    )
    subtotal, kept = Decimal(0), 0
    da, db = next((a, b) for k, _h, a, b, _al in cols if k == "desc")
    row_lines = []
    cur_cells = st.cur_in_cells and rng.random() < 0.8
    for row in spec.rows:
        lines = wrap(row.desc, reg, size, db - da - 16)
        # cases de texte longues (période…) : sur plusieurs lignes elles aussi
        cell_lines = {  # un nombre (« 120 000 ») n'est jamais coupé en deux lignes : il déborde un peu
            k: (
                [row.cells[k].text]
                if re.fullmatch(r"[\d\s.,]+", row.cells[k].text)
                else wrap(row.cells[k].text, reg, size, b - a - 12)
            )
            if k in row.cells
            else []
            for k, _h, a, b, _al in cols
            if k != "desc"
        }
        n = max([len(lines)] + [len(v) for v in cell_lines.values()])
        if cur_cells and any(  # montant + devise sur deux lignes dans une case étroite
            row.cells[k].kind == "money"
            and stringWidth(f"{row.cells[k].text} {cur}", reg, size) > b_ - a_ - 16
            for k, _h, a_, b_, _al in cols
            if k in row.cells
        ):
            n = max(n, 2)
        rh = lh * n + lh * 0.9
        if y + rh > H - M - bottom_reserved and kept:
            break
        kept += 1
        subtotal += row.total
        inst = pen.new_inst()
        for j, line in enumerate(lines):
            pen.text(da + 8, y + lh * 0.45 + j * lh, line, reg, size, "ITEM_DESC", inst=inst)
        for k, _h, a, b, al in cols:
            if k == "desc" or k not in row.cells:
                continue
            cell = row.cells[k]
            parts = cell_lines[k]
            two = (
                cell.kind == "money"
                and cur_cells
                and stringWidth(f"{cell.text} {cur}", reg, size) > b - a - 16
            )
            n_parts = 2 if two else len(parts)
            top = y + lh * 0.45 if valign_top else y + (rh - lh * (n_parts - 1) - size) / 2
            x = a + 8 if al == "left" else b - 8 if al == "right" else (a + b) / 2
            if cell.kind == "money" and cur_cells:
                if two:  # case étroite : la devise passe à la ligne
                    pen.text(x, top, cell.text, reg, size, cell.field, align="right")
                    pen.text(x, top + lh, cur, reg, size, None, align="right")
                else:
                    cw = stringWidth(cur, reg, size) + 5
                    pen.text(x - cw, top, cell.text, reg, size, cell.field, align="right")
                    pen.text(x, top, cur, reg, size, None, align="right")
                continue
            c_inst = pen.new_inst() if cell.field else None
            for j, part in enumerate(parts):
                pen.text(
                    x,
                    top + j * lh,
                    part,
                    reg,
                    size if k != "ref" else size - 0.5,
                    cell.field,
                    align=al,
                    inst=c_inst,
                )
        row_lines.append(y + rh)
        y += rh
    for _ in range(st.empty_rows):
        if y + lh * 1.6 > H - M - bottom_reserved:
            break
        y += lh * 1.6
        row_lines.append(y)
    # traits du tableau
    if st.table in (0, 2):
        pen.rect(L, table_top, span, y - table_top, stroke=grey)
        for _k, _h, a, _b, _al in cols[1:]:
            pen.vline(a, table_top, y, grey)
        for ry in row_lines[:-1]:
            pen.hline(L, R, ry, grey, lw=0.4)
    elif st.table == 1:
        for ry in row_lines:
            pen.hline(L, R, ry, grey, lw=0.4)
    else:
        pen.hline(L, R, y, HexColor("#222222"), lw=0.8)
    y += lh

    # ---- totaux ----
    rate_s = f"{rate:g}".replace(".", ",")
    rows: list[tuple[str, Decimal, str | None]] = []
    net = subtotal
    if discount:
        rem = (subtotal * discount / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        net = subtotal - rem
        rows += [(txt["gross"], subtotal, None), (spec.discount[0], -rem, None)]
    tax = (net * rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = net + tax
    ht_lab = rng.choice(txt["ht"]) + (" net" if discount else "")
    tva_lab = rng.choice(txt["tva"]).format(r=rate_s)
    ttc_lab = rng.choice(txt["ttc"])
    if (
        spec.post_rows
    ):  # après un acompte, « Net à payer » désigne le reste : le total s'appelle « Total TTC »
        ttc_lab = rng.choice(["Total TTC", "Montant TTC", "TOTAL TTC"])
    rows += [(ht_lab, net, "SUBTOTAL"), (tva_lab, tax, "TAX"), (ttc_lab, total, "TOTAL")]
    if spec.post_rows:
        paid = q2(total * Decimal(rng.choice(["0.3", "0.4", "0.5"])))
        rows += [(spec.post_rows[0][0], -paid, None), (spec.post_rows[1][0], total - paid, None)]
    cur_after = rng.random() < 0.85

    def money(x: float, yy: float, value: Decimal, f: str | None, font: str, color=None) -> None:
        """Montant + devise. La devise n'est étiquetée CURRENCY qu'à côté du total."""
        if cur_after:
            cw = stringWidth(cur, font, size) + 5  # écart > 3 pt, sinon pdfplumber colle montant et devise
            pen.text(x - cw, yy, signed(value), font, size, f, align="right", color=color)
            pen.text(x, yy, cur, font, size, "CURRENCY" if f == "TOTAL" else None, align="right", color=color)
        else:
            pen.text(x, yy, signed(value), font, size, f, align="right", color=color)

    def signed(value: Decimal) -> str:
        return amount(value) if value >= 0 else rng.choice(["−", "-", "- "]) + amount(-value)

    totals_style = st.totals if len(rows) <= 4 or st.totals in (0, 1, 3) else 0  # horizontal : 4 montants max
    if totals_style == 3 and spec.post_rows:
        totals_style = 1  # acompte : le bandeau ne s'y prête pas
    longest = max(stringWidth(r[0], bold, size + 1) for r in rows)
    if totals_style == 0 and longest > span * 0.4 - stringWidth("000 000,00 " + cur, bold, size) - 30:
        totals_style = 1  # libellé trop long pour le cadre : lignes simples
    if totals_style == 0:  # cadre à droite, dernière ligne en bandeau sombre
        bx = L + span * rng.choice([0.5, 0.55, 0.6])
        rh = lh * 1.9
        for i, (lab, val, f) in enumerate(rows):
            last = i == len(rows) - 1
            pen.rect(bx, y, R - bx, rh, stroke=grey, fill=accent if last else (light if i == 0 else None))
            color = white if last else None
            font = bold if last else reg
            pen.text(
                bx + 10,
                y + (rh - size) / 2,
                lab,
                bold if (last or i == 0) else reg,
                size + (1 if last else 0),
                None,
                color=color,
            )
            money(R - 10, y + (rh - size) / 2, val, f, font, color)
            y += rh
    elif totals_style == 1:  # lignes simples, libellés alignés à droite
        lx = L + span * 0.72
        for i, (lab, val, f) in enumerate(rows):
            last = i == len(rows) - 1
            if last:
                pen.hline(L + span * 0.5, R, y - 3, HexColor("#222222"))
            font = bold if last else reg
            pen.text(
                lx, y, lab + rng.choice(["", " :"]) if not last else lab, font, size, None, align="right"
            )
            money(R - 4, y, val, f, font)
            y += lh * 1.25
    elif totals_style == 3:  # bandeau : « Total HT : … | TVA … : … » à gauche, NET À PAYER en gros à droite
        box_h = lh * 3.6
        pen.rect(L, y, span, box_h, fill=light, stroke=grey)
        pen.vline(L + 2, y, y + box_h, accent, lw=3)
        xx, yy = L + 12, y + lh * 0.7
        for lab_, val, f in rows[:-1]:
            w_need = stringWidth(f"{lab_} : {amount(abs(val))} {cur} |", bold, size) + 20
            if xx + w_need > L + span * 0.62:
                xx, yy = L + 12, yy + lh
            xx += pen.text(xx, yy, lab_ + " :", bold, size, None) + 5
            xx += pen.text(xx, yy, signed(val), reg, size, f) + 5
            xx += pen.text(xx, yy, cur, reg, size, None) + 5
            xx += pen.text(xx, yy, "|", reg, size, None, color=muted) + 5
        lab_, val, f = rows[-1]
        pen.text(R - 10, y + lh * 0.5, lab_.upper(), bold, size, None, align="right", color=accent)
        bsize = size + 5
        cw = stringWidth(cur, bold, bsize) + 6
        pen.text(R - 10 - cw, y + lh * 1.6, amount(val), bold, bsize, "TOTAL", align="right")
        pen.text(R - 10, y + lh * 1.6, cur, bold, bsize, "CURRENCY", align="right")
        y += box_h
    else:  # tableau horizontal : une colonne par montant
        cw = span / len(rows)
        pen.rect(L, y, span, lh * 1.5, fill=light, stroke=grey)
        pen.rect(L, y + lh * 1.5, span, lh * 1.7, stroke=grey)
        for i, (lab, val, f) in enumerate(rows):
            pen.text(L + i * cw + cw / 2, y + lh * 0.35, lab, bold, size - 0.5, None, align="center")
            money(L + (i + 1) * cw - 8, y + lh * 1.5 + lh * 0.45, val, f, bold if f == "TOTAL" else reg)
            if i:
                pen.vline(L + i * cw, y, y + lh * 3.2, grey)
        y += lh * 3.2
    y += lh

    # ---- montant en lettres, conditions, RIB ----
    if st.words_total and spec.words_total_ok:
        dh, cts = divmod(int((total * 100).to_integral_value()), 100)
        unit_name = "dirhams" if dh > 1 else "dirham"
        phrase = f"{en_lettres(dh)} {unit_name}" + (f" et {en_lettres(cts)} centimes" if cts else "") + " TTC"
        intro = rng.choice(
            [
                "Arrêtée la présente facture à la somme de :",
                "Arrêté la présente facture à la somme de",
                "Montant en lettres :",
            ]
        )
        for line in wrap(f"{intro} {phrase[0].upper() + phrase[1:]}.", reg, size, span):
            pen.text(L, y, line, reg, size, None)
            y += lh
        y += lh * 0.5
    cond = [
        rng.choice(
            [
                "Mode de paiement : "
                + rng.choice(["Virement bancaire", "Chèque", "Effet", "Espèces", "Virement"])
                + (f" à {due_days} jours date de facture" if due_days else ""),
                f"Règlement : {rng.choice(['à réception', 'à 30 jours fin de mois', 'à 60 jours'])}",
            ]
        )
    ]
    if st.profile == "MA":
        rib = f"{digits(rng, 3)} {digits(rng, 3)} {digits(rng, 16)} {digits(rng, 2)}"
        if rng.random() < 0.5:
            tail = " ".join(digits(rng, k) for k in (4, 2, 3, 7, 2))
            rib = f"{rib[:7]} {tail}"
        cond.append(f"Coordonnées bancaires (RIB) : {rib}")
        cond.append(
            f"Banque : {rng.choice(MA_BANQUES)}"
            + (f" — Agence {rng.choice(MA_VILLES)[0]}" if rng.random() < 0.5 else "")
        )
    else:
        cond.append(f"IBAN : {fake.iban()}")
        cond.append(
            rng.choice(
                [
                    "Pénalités de retard : 3 fois le taux d'intérêt légal.",
                    "Indemnité forfaitaire pour frais de recouvrement : 40 €.",
                    "Pas d'escompte pour paiement anticipé.",
                ]
            )
        )
    cond = spec.payment + cond if spec.payment and rng.random() < 0.7 else cond + spec.payment
    with_bar = rng.random() < 0.5
    head = rng.choice(txt["cond"])
    footer_top = H - M - lh * 2.5  # ne jamais écrire sur le pied de page
    if y + lh * 2.2 > footer_top:
        cond = []
    else:
        pen.text(L + (10 if with_bar else 0), y, head, bold, size, None)
    y0 = y
    y += lh * 1.2
    for line in cond[: rng.randint(min(1, len(cond)), len(cond))]:
        for part in wrap(line, reg, size, span - 12):
            if y + lh > footer_top:
                break
            pen.text(L + (10 if with_bar else 0), y, part, reg, size, None)
            y += lh
    if with_bar:
        pen.vline(L + 2, y0 - 2, y - 2, accent, lw=2)
    if rng.random() < 0.4 and y + lh * 1.5 < footer_top:
        sx = L + span * 0.65
        pen.text(
            sx,
            y + lh * 0.5,
            rng.choice(["Cachet et signature", "Signature et cachet du fournisseur", "Bon pour accord"]),
            reg,
            size - 0.5,
            None,
            color=muted,
        )

    # ---- pied de page légal ----
    fy = H - M + 4
    pen.hline(L, R, fy - lh * 0.6, grey, lw=0.4)
    if st.profile == "MA":
        legal = [
            f"{vendor.name}",
            f"Capital {amount(Decimal(rng.choice([10000, 100000, 500000, 1000000])))[:-3]} {cur}",
            f"RC {rng.choice(MA_VILLES)[0]} {rng.randint(10000, 699999)}",
            f"IF {digits(rng, 8)}",
            f"ICE {digits(rng, 15)}",
            f"Patente {digits(rng, 8)}",
            f"CNSS {digits(rng, 7)}",
        ]
    else:
        legal = [
            vendor.name,
            f"{rng.choice(['SARL', 'SAS'])} au capital de {rng.choice([1000, 5000, 10000, 50000])} €",
            f"RCS {fake.city()} {fake.siren()}",
            f"APE {rng.randint(1000, 9999)}Z",
        ]
    legal = legal[: rng.randint(3, len(legal))]
    segs: list[tuple[str, str | None]] = [(x, None) for x in legal]
    if addr_in_footer:  # « Siège : 48 Rue …, Casablanca » juste après le nom
        segs.insert(1, (", ".join(vendor_addr_full), "VENDOR_ADDRESS"))
    sep_f = rng.choice([" — ", " - ", " | ", " · "])
    fsize, fx, line_no = size - 1.5, L, 0
    max_x = L + span * 0.8
    for k, (text, fld) in enumerate(segs):
        prefix = (sep_f.strip() + " " if k else "") + ("Siège : " if fld and rng.random() < 0.5 else "")
        if stringWidth("Siège : " + text, reg, fsize) + 8 > max_x - L:
            continue  # trop long même seul sur une ligne : on ne l'écrit pas
        need = stringWidth(prefix + text, reg, fsize) + 4
        if fx + need > max_x and fx > L:
            line_no += 1
            fx, prefix = L, prefix.removeprefix(sep_f.strip() + " ")
            if line_no > 1:
                break
        fy_k = fy + line_no * lh * 0.9
        if prefix:  # écart > 3 pt entre deux écritures, sinon pdfplumber colle les mots
            fx += pen.text(fx, fy_k, prefix.strip(), reg, fsize, None, color=muted) + 5
        fx += pen.text(fx, fy_k, text, reg, fsize, fld, color=muted) + 5
    if rng.random() < 0.7:
        pen.text(
            R,
            H - M + 4,
            rng.choice(["Page 1 / 1", "Page 1 sur 1", "Page 1 of 1", "1/1"]),
            reg,
            size - 1.5,
            None,
            align="right",
            color=muted,
        )

    c.showPage()
    c.save()

    # ---- étiquettes sur les mots relus par pdfplumber ----
    parsed = parse_pdf(pdf_path)
    page = Page(number=1, width=W, height=H, words=[])
    misses = relabel_page(page, pen.written, parsed.pages[0])
    doc = Document(id=doc_id, source="synthetic-pro", split=split_for_template(st.template_id), pages=[page])
    doc.fields = fields_from_labels(page)
    # statistiques de contrôle (pas sérialisées dans le JSONL)
    doc.stats = {
        "template": st.template_id,
        "profile": st.profile,
        "unmatched_words": misses,
        "items": kept,
        "family": st.family,
        "total": str(total),
    }
    return doc
