"""Familles de factures : ce qui change d'un TYPE de facture à l'autre (v10).

Le test sur plusFacteurs.pdf (v9) a montré que le modèle connaissait un seul type : la facture « classique »
(désignation / qté / PU / total). Chaque famille décrit ici :
- les colonnes du tableau et le contenu des lignes (avec le champ de chaque case) ;
- les informations en plus dans le bloc numéro / dates (période, n° de contrat, n° de commande…) ;
- les lignes après le total (acompte, reste à payer) et les conditions de paiement ;
- les libellés (français ou anglais).

Règles d'étiquetage communes (à garder identiques partout, sinon le modèle apprend des contradictions) :
- ITEM_QTY = le nombre seulement (« 42 500 000 », « 310 ») ; l'unité (« kWh », « tokens ») reste O ;
- une période (« 01/12 – 31/12/2026 »), un index de compteur, une remise, un acompte restent O ;
- TOTAL = total TTC de la facture ; « Reste à payer » après un acompte reste O ;
- la devise n'est CURRENCY qu'à côté du TOTAL.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

FAMILIES = ["standard", "utility", "telecom", "ecommerce", "fees"]
FAMILY_WEIGHTS = [40, 15, 15, 15, 15]

D2 = Decimal("0.01")


def q2(x: Decimal) -> Decimal:
    return x.quantize(D2, rounding=ROUND_HALF_UP)


@dataclass
class Cell:
    text: str
    field: str | None = None
    kind: str = "text"  # "money" (on peut y coller la devise), "num", "text"


@dataclass
class Row:
    desc: str
    cells: dict[str, Cell]
    total: Decimal


@dataclass
class Spec:
    lang: str = "fr"
    titles: list[str] = field(default_factory=lambda: ["FACTURE", "Facture"])
    columns: list[tuple[str, str, float, float, str]] = field(
        default_factory=list
    )  # clé, titre, début, fin, align
    rows: list[Row] = field(default_factory=list)
    meta_extra: list[tuple[str, str]] = field(default_factory=list)  # pièges dans le bloc numéro / dates
    discount: tuple[str, Decimal] | None = None  # remise avant HT : (libellé, montant positif)
    post_rows: list[tuple[str, Decimal]] = field(default_factory=list)  # après le TOTAL, étiquetés O
    payment: list[str] = field(default_factory=list)  # lignes de conditions propres à la famille
    customer_person: bool = False
    vendor_name: str | None = None
    words_total_ok: bool = True


# --------------------------------------------------------------------------------- libellés
LABELS = {
    "fr": dict(
        num=["Facture N°", "N° Facture", "Numéro", "Facture n°", "Réf. facture"],
        date=["Date", "Date d'émission", "Date de facture", "Date facture", "Émise le"],
        due=["Date d'échéance", "Échéance", "À régler avant le", "Date limite de paiement"],
        vendor=["ÉMETTEUR", "ÉMETTEUR (VENDEUR / PRESTATAIRE)", "FOURNISSEUR", "DE", "EXPÉDITEUR"],
        customer=["FACTURÉ À (CLIENT)", "CLIENT", "FACTURER À", "DESTINATAIRE", "À", "TITULAIRE DU CONTRAT"],
        ht=["Total HT", "Montant HT", "Total H.T.", "Sous-total HT"],
        tva=["TVA {r} %", "TVA ({r}%)", "Montant TVA {r} %", "T.V.A {r}%"],
        ttc=["Net à payer TTC", "Total TTC", "Montant TTC", "Net à payer", "TOTAL TTC", "Total à payer"],
        gross="Total HT brut",
        cond=["Conditions et modalités de règlement :", "Conditions de paiement", "Règlement", "Paiement"],
        page=["Page 1 / 1", "Page 1 sur 1", "Page 1 of 1", "1/1"],
        sign=["Cachet et signature", "Signature et cachet du fournisseur", "Bon pour accord"],
        object="Objet :",
    ),
}


def fmt_num(n: Decimal, style: int) -> str:
    """Grand nombre entier avec séparateur de milliers : 42 500 000 / 42.500.000 / 42,500,000."""
    s = f"{int(n):,}"
    return s.replace(",", {0: " ", 1: "", 2: ".", 3: " ", 4: ","}[style])


# --------------------------------------------------------------------------------- familles
def standard(rng, ctx) -> Spec:
    from veridoc.synth.invoice_pro import FOURNITURES, PRESTATIONS, UNITES, fmt_qty

    pool = PRESTATIONS if rng.random() < 0.5 else FOURNITURES
    variant = rng.randrange(5)
    desc_h = rng.choice(["Désignation", "Description", "Désignation / Description", "Libellé", "Article"])
    qty_h, pu_h = (
        rng.choice(["Qté", "Quantité", "Qte"]),
        rng.choice(["Prix unitaire HT", "P.U. HT", "PU HT", "Prix U."]),
    )
    tot_h = rng.choice(["Total HT", "Montant HT", "Montant"])
    cols = {
        0: [
            ("desc", desc_h, 0, 0.46, "left"),
            ("qty", qty_h, 0.46, 0.56, "right"),
            ("unit", pu_h, 0.56, 0.78, "right"),
            ("total", tot_h, 0.78, 1, "right"),
        ],
        1: [
            ("ref", rng.choice(["Réf.", "Code", "Référence"]), 0, 0.12, "left"),
            ("desc", desc_h, 0.12, 0.52, "left"),
            ("qty", qty_h, 0.52, 0.61, "right"),
            ("unit", pu_h, 0.61, 0.8, "right"),
            ("total", tot_h, 0.8, 1, "right"),
        ],
        2: [
            ("desc", desc_h, 0, 0.44, "left"),
            ("u", rng.choice(["Unité", "U"]), 0.44, 0.52, "center"),
            ("qty", qty_h, 0.52, 0.61, "right"),
            ("unit", pu_h, 0.61, 0.8, "right"),
            ("total", tot_h, 0.8, 1, "right"),
        ],
        3: [
            ("desc", desc_h, 0, 0.42, "left"),
            ("qty", qty_h, 0.42, 0.51, "right"),
            ("unit", pu_h, 0.51, 0.7, "right"),
            ("disc", "Remise", 0.7, 0.8, "right"),
            ("total", tot_h, 0.8, 1, "right"),
        ],
        4: [
            ("desc", desc_h, 0, 0.44, "left"),
            ("unit", pu_h, 0.44, 0.63, "right"),
            ("qty", qty_h, 0.63, 0.72, "right"),
            ("vat", "TVA", 0.72, 0.8, "right"),
            ("total", tot_h, 0.8, 1, "right"),
        ],
    }[variant]
    rows = []
    line_disc = Decimal(rng.choice([0, 0, 5, 10])) if variant == 3 else Decimal(0)
    for _ in range(rng.choice([1, 2, 3, 3, 4, 5, 6, 8, 10, 12])):
        unit = rng.choice(UNITES)
        if unit in ("h", "J", "m²", "ml", "kg", "T") and rng.random() < 0.4:
            qty = Decimal(rng.randint(1, 400)) / 4
        elif rng.random() < 0.08:
            qty = Decimal(rng.choice([1200, 2500, 15000, 120000]))
        else:
            qty = Decimal(rng.choice([1, 1, 1, 2, 3, 4, 5, 6, 10, 12, 20, 25, 50, 100]))
        price = Decimal(rng.choice([rng.randint(5, 900) * 100, rng.randint(150, 250000)])) / 100
        if qty > 1000:
            price = Decimal(rng.randint(5, 900)) / 100
        total = q2(qty * price * (1 - line_disc / 100))
        rows.append(
            Row(
                rng.choice(pool),
                {
                    "qty": Cell(
                        fmt_qty(qty) if qty < 1000 else fmt_num(qty, ctx.amount_style), "ITEM_QTY", "num"
                    ),
                    "unit": Cell(ctx.amount(price), "ITEM_UNIT_PRICE", "money"),
                    "total": Cell(ctx.amount(total), "ITEM_PRICE", "money"),
                    "u": Cell(unit),
                    "ref": Cell(f"{rng.choice(['ART', 'REF', 'P', 'SRV'])}-{ctx.digits(4)}"),
                    "vat": Cell(f"{ctx.rate:g} %".replace(".", ",")),
                    "disc": Cell(f"{line_disc:g} %"),
                },
                total,
            )
        )
    spec = Spec(columns=cols, rows=rows, titles=["FACTURE", "FACTURE", "Facture"])
    if rng.random() < 0.15:
        pct = Decimal(rng.choice([3, 5, 10, 15]))
        spec.discount = (f"Remise {pct:g} %", pct)
    if rng.random() < 0.1:
        spec.post_rows = [("Acompte versé", None), ("Reste à payer", None)]
    return spec


def utility(rng, ctx) -> Spec:
    """Électricité / eau : index, tranches, période de consommation, redevances, taxes."""
    region = rng.choice(
        [
            "Casablanca-Settat",
            "Rabat-Salé-Kénitra",
            "Marrakech-Safi",
            "Fès-Meknès",
            "Souss-Massa",
            "Tanger-Tétouan-Al Hoceïma",
            "l'Oriental",
            "Béni Mellal-Khénifra",
        ]
    )
    name = rng.choice(
        [
            f"Société Régionale Multiservices {region}",
            f"Régie de Distribution d'Eau et d'Électricité de {ctx.city}",
            f"SRM {region}",
            f"Régie Autonome Intercommunale de {ctx.city}",
        ]
    )
    start = date(ctx.d.year, ctx.d.month, 1) - timedelta(days=rng.choice([28, 30, 31, 60]))
    end = ctx.d - timedelta(days=rng.randint(1, 8))
    idx = rng.randint(1000, 40000)
    rows = []
    bounds = (
        [(0, 100), (101, 150), (151, 210), (211, 310), (311, 510)]
        if rng.random() < 0.5
        else [(0, 100), (101, 200), (201, 300), (301, 500)]
    )
    used = rng.randint(60, 480)
    remaining, last = used, idx
    for i, (a, b) in enumerate(bounds, start=1):
        if remaining <= 0:
            break
        q = min(remaining, b - a + (1 if a == 0 else 1))
        remaining -= q
        pu = Decimal(rng.randint(7800, 16500)) / 10000
        total = q2(Decimal(q) * pu)
        rows.append(
            Row(
                f"Électricité — Tranche {i} ({a} à {b} kWh)",
                {
                    "old": Cell(fmt_num(Decimal(last), 0)),
                    "new": Cell(fmt_num(Decimal(last + q), 0)),
                    "qty": Cell(str(q), "ITEM_QTY", "num"),
                    "unit_l": Cell("kWh"),
                    "unit": Cell(f"{pu:.4f}".replace(".", ","), "ITEM_UNIT_PRICE", "num"),
                    "total": Cell(ctx.amount(total), "ITEM_PRICE", "money"),
                },
                total,
            )
        )
        last += q
    if rng.random() < 0.7:  # eau
        m3 = rng.randint(4, 40)
        pu = Decimal(rng.randint(28000, 98000)) / 10000
        total = q2(m3 * pu)
        wi = rng.randint(100, 3000)
        rows.append(
            Row(
                rng.choice(
                    [
                        "Eau potable & Assainissement liquide (Tranche 1 & 2)",
                        "Eau potable",
                        "Consommation d'eau potable",
                    ]
                ),
                {
                    "old": Cell(fmt_num(Decimal(wi), 0)),
                    "new": Cell(fmt_num(Decimal(wi + m3), 0)),
                    "qty": Cell(str(m3), "ITEM_QTY", "num"),
                    "unit_l": Cell("m³"),
                    "unit": Cell(f"{pu:.4f}".replace(".", ","), "ITEM_UNIT_PRICE", "num"),
                    "total": Cell(ctx.amount(total), "ITEM_PRICE", "money"),
                },
                total,
            )
        )
    for desc in rng.sample(
        [
            "Redevance fixe compteur électrique",
            "Location et entretien compteur",
            "Redevance assainissement",
            "Taxe pour la Promotion du Paysage Audiovisuel (TPPAN)",
            "Timbre",
        ],
        rng.randint(1, 3),
    ):
        amt = Decimal(rng.randint(500, 4000)) / 100
        rows.append(
            Row(
                desc,
                {
                    "old": Cell("—"),
                    "new": Cell("—"),
                    "qty": Cell(rng.choice(["—", "1 mois", "1"])),
                    "unit_l": Cell(""),
                    "unit": Cell(ctx.amount(amt), "ITEM_UNIT_PRICE", "money"),
                    "total": Cell(ctx.amount(amt), "ITEM_PRICE", "money"),
                },
                amt,
            )
        )
    cols = [
        ("desc", "Rubrique de consommation", 0, 0.36, "left"),
        ("old", "Ancien index", 0.36, 0.48, "right"),
        ("new", "Nouvel index", 0.48, 0.6, "right"),
        ("qty", "Conso.", 0.6, 0.69, "right"),
        ("unit_l", "Unité", 0.69, 0.76, "center"),
        ("unit", "Prix unit.", 0.76, 0.87, "right"),
        ("total", "Montant HT", 0.87, 1, "right"),
    ]
    if rng.random() < 0.4:
        cols = [c for c in cols if c[0] != "unit_l"]
        cols = [
            ("desc", "Rubrique", 0, 0.38, "left"),
            ("old", "Index ancien", 0.38, 0.5, "right"),
            ("new", "Index nouveau", 0.5, 0.63, "right"),
            ("qty", "Consommation", 0.63, 0.76, "right"),
            ("unit", "P.U.", 0.76, 0.87, "right"),
            ("total", "Montant", 0.87, 1, "right"),
        ]
    fmt = ctx.fmt_date
    return Spec(
        titles=["FACTURE", "FACTURE D'ÉLECTRICITÉ ET D'EAU", "Facture de consommation", "FACTURE MENSUELLE"],
        columns=cols,
        rows=rows,
        customer_person=True,
        vendor_name=name,
        words_total_ok=False,
        meta_extra=[
            (rng.choice(["N° de contrat", "Police Électricité", "N° police"]), ctx.digits(10)),
            ("Période", f"du {fmt(start)} au {fmt(end)}"),
            ("Date de relevé", fmt(end)),
            (
                rng.choice(["Puissance souscrite", "Calibre compteur"]),
                rng.choice(["6 kVA", "9 kVA", "15 A", "30 A (Triphasé)"]),
            ),
        ],
        payment=[
            rng.choice(
                [
                    "Paiement en agence, par prélèvement ou sur l'application mobile.",
                    "Prélèvement automatique sur votre compte bancaire.",
                    "À régler avant la date limite pour éviter les frais de coupure.",
                ]
            )
        ],
    )


def telecom(rng, ctx) -> Spec:
    from veridoc.synth.invoice_pro import MA_PREFIX

    name = rng.choice(
        [
            f"{rng.choice(MA_PREFIX)} Télécom",
            f"{rng.choice(MA_PREFIX)} Fibre & Mobile",
            f"{rng.choice(MA_PREFIX)} Connect SA",
            f"Opérateur {rng.choice(MA_PREFIX)} Telecom",
        ]
    )
    start = date(ctx.d.year, ctx.d.month, 1)
    end = start + timedelta(days=rng.choice([29, 30]))
    prev_s, prev_e = start - timedelta(days=30), start - timedelta(days=1)
    offers = [
        "Forfait Fibre Pro {n} Mbps Symétrique (IP fixe incluse)",
        "Forfait Mobile Entreprise {n} Go",
        "Flotte mobile — {k} lignes illimitées 5G ({n} Go/ligne)",
        "Option Standard téléphonique cloud (SVI + {k} numéros SDA)",
        "Location routeur Wi-Fi 6 Pro",
        "Communications hors forfait : appels internationaux zone Europe ({n} min)",
        "Option sécurité (pare-feu managé)",
        "Abonnement ligne fixe professionnelle",
        "Pack Internet 4G Box",
        "Frais de mise en service",
        "Option roaming Europe (pass {n} jours)",
    ]
    rows = []
    for _ in range(rng.randint(2, 7)):
        desc = rng.choice(offers).format(n=rng.choice([20, 50, 100, 200, 500, 1000]), k=rng.randint(2, 8))
        hors = "hors forfait" in desc
        qty = Decimal(rng.choice([1, 1, 1, 2, 3, 5]))
        pu = Decimal(rng.randint(2500, 120000)) / 100
        total = q2(qty * pu)
        s, e = (prev_s, prev_e) if hors else (start, end)
        per = rng.choice(
            [
                f"{s:%d/%m} – {ctx.fmt_date(e)}",
                f"du {ctx.fmt_date(s)} au {ctx.fmt_date(e)}",
                f"{s:%d/%m} - {e:%d/%m}",
            ]
        )
        rows.append(
            Row(
                desc,
                {
                    "per": Cell(per),
                    "qty": Cell(str(qty), "ITEM_QTY", "num"),
                    "unit": Cell(ctx.amount(pu), "ITEM_UNIT_PRICE", "money"),
                    "total": Cell(ctx.amount(total), "ITEM_PRICE", "money"),
                },
                total,
            )
        )
    cols = [
        (
            "desc",
            rng.choice(["Détail des abonnements et services", "Désignation", "Service"]),
            0,
            0.42,
            "left",
        ),
        ("per", "Période", 0.42, 0.62, "left"),
        ("qty", "Qté", 0.62, 0.69, "right"),
        ("unit", "PU HT", 0.69, 0.84, "right"),
        ("total", "Montant HT", 0.84, 1, "right"),
    ]
    r = rng.random()
    if r < 0.3:
        cols = [
            ("desc", "Désignation", 0, 0.48, "left"),
            ("per", "Période", 0.48, 0.7, "left"),
            ("unit", "Prix HT", 0.7, 0.85, "right"),
            ("total", "Total HT", 0.85, 1, "right"),
        ]
    elif r < 0.65:
        # v10.3 : pas de quantité ni de prix unitaire, mais « Montant HT | Montant TTC » par ligne.
        # Le montant HT est le prix de la ligne (ITEM_PRICE) ; le TTC de la ligne reste O.
        for row in rows:
            row.cells["ttc"] = Cell(ctx.amount(q2(row.total * (1 + ctx.rate / 100))), None, "money")
            row.cells["total"] = Cell(row.cells["total"].text, "ITEM_PRICE", "money")
        cols = [
            ("desc", rng.choice(["Détail de l'abonnement et des communications", "Désignation", "Service"]),
             0, 0.5, "left"),
            ("per", "Période", 0.5, 0.66, "left"),
            ("total", "Montant HT", 0.66, 0.83, "right"),
            ("ttc", "Montant TTC", 0.83, 1, "right"),
        ]
    return Spec(
        titles=["FACTURE", "FACTURE TÉLÉCOM", "Votre facture", "FACTURE MENSUELLE"],
        columns=cols,
        rows=rows,
        vendor_name=name,
        meta_extra=[
            (rng.choice(["N° client", "Compte client", "N° de compte"]), ctx.digits(9)),
            ("Période de facturation", f"du {ctx.fmt_date(start)} au {ctx.fmt_date(end)}"),
            (
                rng.choice(["Ligne principale", "N° d'appel"]),
                f"05 22 {ctx.digits(2)} {ctx.digits(2)} {ctx.digits(2)}",
            ),
        ],
        payment=[
            rng.choice(
                [
                    f"Prélèvement le {ctx.fmt_date(ctx.d + timedelta(days=15))} "
                    f"sur la carte finissant par *{ctx.digits(4)}.",
                    "Prélèvement automatique — "
                    + rng.choice(["Banque Populaire", "CIH Bank", "Attijariwafa bank"])
                    + f" — compte finissant par {ctx.digits(4)}.",
                    "Paiement en ligne sur votre espace client.",
                ]
            )
        ],
    )


def ecommerce(rng, ctx) -> Spec:
    from veridoc.synth.invoice_pro import MA_PREFIX

    name = rng.choice(
        [
            f"{rng.choice(MA_PREFIX)} Shop",
            f"{rng.choice(MA_PREFIX)} Store SARL",
            f"{rng.choice(MA_PREFIX)} Distribution SARL",
            f"Marché {rng.choice(MA_PREFIX)} en ligne",
        ]
    )
    products = [
        "Casque audio sans fil à réduction de bruit active (noir)",
        "Machine à expresso automatique avec broyeur 15 bars",
        "Câble tressé USB-C vers USB-C 240 W (2 mètres)",
        "Aspirateur robot laveur avec station",
        "Smartphone 6,7 pouces 256 Go (bleu nuit)",
        "Montre connectée sport GPS",
        "Friteuse sans huile 5,5 L",
        "Sac à dos ordinateur 15,6 pouces imperméable",
        "Ensemble de casseroles inox (6 pièces)",
        "Lampe de bureau LED à intensité réglable",
        "Chargeur rapide 65 W GaN 3 ports",
        "Clavier mécanique rétroéclairé",
        "Tapis de yoga antidérapant 6 mm",
        "Parfum eau de toilette 100 ml",
        "Bouilloire électrique 1,7 L",
    ]
    rows = []
    for _ in range(rng.randint(1, 6)):
        qty = Decimal(rng.choice([1, 1, 1, 2, 3]))
        pu = Decimal(rng.randint(4900, 690000)) / 100
        total = q2(qty * pu)
        rows.append(
            Row(
                rng.choice(products),
                {
                    "qty": Cell(str(qty), "ITEM_QTY", "num"),
                    "sku": Cell(f"SKU-{ctx.digits(6)}"),
                    "unit": Cell(ctx.amount(pu), "ITEM_UNIT_PRICE", "money"),
                    "total": Cell(ctx.amount(total), "ITEM_PRICE", "money"),
                },
                total,
            )
        )
    if rng.random() < 0.7:  # la livraison est une ligne comme une autre
        fee = Decimal(rng.choice([2000, 2900, 3500, 4900])) / 100
        rows.append(
            Row(
                rng.choice(
                    [
                        "Frais de livraison express à domicile",
                        "Livraison standard (48-72 h)",
                        f"Frais de livraison (colis suivi #{ctx.digits(5)})",
                    ]
                ),
                {
                    "qty": Cell("1", "ITEM_QTY", "num"),
                    "sku": Cell("—"),
                    "unit": Cell(ctx.amount(fee), "ITEM_UNIT_PRICE", "money"),
                    "total": Cell(ctx.amount(fee), "ITEM_PRICE", "money"),
                },
                fee,
            )
        )
    cols = [
        ("desc", rng.choice(["Article", "Produit", "Désignation"]), 0, 0.5, "left"),
        ("qty", "Qté", 0.5, 0.58, "right"),
        ("unit", "Prix unitaire HT", 0.58, 0.79, "right"),
        ("total", "Total HT", 0.79, 1, "right"),
    ]
    if rng.random() < 0.4:
        cols = [
            ("sku", "Réf.", 0, 0.14, "left"),
            ("desc", "Article", 0.14, 0.55, "left"),
            ("qty", "Qté", 0.55, 0.62, "right"),
            ("unit", "PU HT", 0.62, 0.8, "right"),
            ("total", "Total HT", 0.8, 1, "right"),
        ]
    order_d = ctx.d - timedelta(days=rng.randint(0, 5))
    spec = Spec(
        titles=["FACTURE", "Facture", "FACTURE DE VENTE"],
        columns=cols,
        rows=rows,
        customer_person=True,
        vendor_name=name,
        words_total_ok=False,
        meta_extra=[
            ("N° de commande", f"{rng.choice(['CMD', 'KM', 'WEB'])}-{ctx.digits(7)}"),
            ("Date de commande", ctx.fmt_date(order_d)),
            ("Livraison prévue", ctx.fmt_date(order_d + timedelta(days=rng.randint(1, 5)))),
        ],
        payment=[
            rng.choice(
                [
                    f"Payé par carte bancaire **** {ctx.digits(4)}",
                    "Paiement à la livraison (espèces)",
                    "Payé en ligne — transaction n° " + ctx.digits(10),
                ]
            ),
            rng.choice(
                ["Garantie 2 ans. Retour gratuit sous 7 jours.", "Conservez cette facture pour la garantie."]
            ),
        ],
    )
    if rng.random() < 0.5:
        amt = Decimal(rng.choice([5, 10, 15]))
        spec.discount = (
            rng.choice([f"Code promo BIENVENUE{int(amt)} (-{amt:g} %)", f"Remise fidélité {amt:g} %"]),
            amt,
        )
    return spec


def fees(rng, ctx) -> Spec:
    """Honoraires par phases : pas de quantité, avancement en %, acompte."""
    phases = [
        "Diagnostic et campagne de mesures thermographiques sur les lignes de production",
        "Modélisation numérique CFD et plan d'expériences (DoE) pour l'optimisation des échangeurs",
        "Élaboration du cahier des charges techniques et du dossier de consultation",
        "Étude de faisabilité technico-économique et calcul du retour sur investissement (ROI)",
        "Assistance à la passation des marchés",
        "Suivi et réception des travaux",
        "Audit organisationnel et cartographie des processus",
        "Rédaction du rapport final et restitution",
        "Conception architecturale (esquisse et avant-projet)",
        "Dossier d'autorisation de construire",
        "Expertise judiciaire et rapport d'expertise",
        "Mission de conseil juridique (forfait)",
    ]
    rows = []
    for i, p in enumerate(rng.sample(phases, rng.randint(2, 5)), start=1):
        amt = Decimal(rng.randint(30, 600) * 100)
        pct = rng.choice([100, 100, 50, 30, 60])
        cells = {
            "ph": Cell(f"Phase {i}" if rng.random() < 0.7 else f"P{i}"),
            "pct": Cell(f"{pct} %"),
            "total": Cell(ctx.amount(amt), "ITEM_PRICE", "money"),
        }
        if rng.random() < 0.5:
            cells["base"] = Cell(ctx.amount(q2(amt * 100 / pct)), None, "money")
        else:
            cells["base"] = Cell(ctx.amount(amt), "ITEM_UNIT_PRICE", "money")
        rows.append(Row(p, cells, amt))
    cols = [
        ("ph", "Phase", 0, 0.1, "left"),
        ("desc", "Description de la mission", 0.1, 0.56, "left"),
        ("base", "Montant de la phase", 0.56, 0.74, "right"),
        ("pct", "Avanc.", 0.74, 0.82, "right"),
        ("total", "Honoraires HT", 0.82, 1, "right"),
    ]
    if rng.random() < 0.4:
        cols = [
            ("ph", "Phase", 0, 0.12, "left"),
            ("desc", "Prestation", 0.12, 0.7, "left"),
            ("total", "Montant HT", 0.7, 1, "right"),
        ]
    spec = Spec(
        titles=["NOTE D'HONORAIRES", "FACTURE D'HONORAIRES", "FACTURE", "Note d'honoraires"],
        columns=cols,
        rows=rows,
        vendor_name=rng.choice(
            [
                f"Cabinet {ctx.surname} & Associés",
                f"Bureau d'études {ctx.prefix} Ingénierie",
                f"Cabinet {ctx.surname} — Avocats",
                f"{ctx.prefix.upper()}-INGÉNIERIE & CONSEIL",
            ]
        ),
        meta_extra=[
            ("Réf. marché", f"{ctx.digits(2)}/{ctx.d.year}"),
            (
                "Objet",
                rng.choice(
                    [
                        "Mission d'assistance technique",
                        "Étude d'efficacité énergétique",
                        "Mission de maîtrise d'œuvre",
                        "Conseil et accompagnement",
                    ]
                ),
            ),
        ],
    )
    if rng.random() < 0.5:
        spec.post_rows = [("Acompte déjà versé", None), ("Reste à payer", None)]
    return spec


BUILDERS = {
    "standard": standard,
    "utility": utility,
    "telecom": telecom,
    "ecommerce": ecommerce,
    "fees": fees,
}


def pick_family(rng: random.Random) -> str:
    return rng.choices(FAMILIES, weights=FAMILY_WEIGHTS)[0]
