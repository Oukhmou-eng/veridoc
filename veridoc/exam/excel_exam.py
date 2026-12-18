"""Examen Excel : 4 factures écrites À LA MAIN, avec des mises en page que le générateur ne fait pas.

Chaque cellule est posée ici avec son étiquette (comme plusFacteurs_labels.json pour le PDF). Les fichiers
sont recréés à chaque examen dans data/exam/excel/ : rien à télécharger, rien à annoter.

Ce qui change par rapport au générateur xlsx_pro :
1. modèle « bureautique » : QTÉ en PREMIÈRE colonne, blocs « FACTURER À » et « EXPÉDIER À » côte à côte
   (l'adresse de livraison reste O), frais de port, en euros ;
2. facture de travaux (BTP) marocaine : lots avec titres et sous-totaux de lot (O), désignations fusionnées
   sur deux colonnes, montant en lettres, colonne masquée ;
3. prestations au temps passé : en-tête en tableau libellé / valeur à gauche, colonnes « Heures | Taux
   horaire », devise dans une case à part, formules ;
4. export de logiciel comptable : tout petit, une ligne d'en-tête « clé : valeur », TVA et TTC par ligne
   (le TTC de ligne reste O), deuxième feuille de règlement.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from veridoc.parsers.xlsx import parse_xlsx
from veridoc.schema import Document
from veridoc.synth.xlsx_pro import Put, label_document


class _W:
    def __init__(self, ws):
        self.ws, self.labels, self.n = ws, {}, 0

    def __call__(
        self,
        coord: str,
        value,
        field: str | None = None,
        *,
        inst: int | None = None,
        segs=None,
        fmt=None,
        bold=False,
        size=None,
        align=None,
        wrap=False,
        merge=None,
        fill=None,
    ):
        c = self.ws[coord]
        c.value = value
        if fmt:
            c.number_format = fmt
        if bold or size:
            c.font = Font(bold=bold, size=size or 11)
        if align or wrap:
            c.alignment = Alignment(horizontal=align, wrap_text=wrap, vertical="top" if wrap else None)
        if fill:
            c.fill = PatternFill("solid", fgColor=fill)
        if merge:
            self.ws.merge_cells(f"{coord}:{merge}")
        self.n += 1
        self.labels[coord] = Put(field, segs, inst if inst is not None else self.n)

    def widths(self, **w):
        for col, width in w.items():
            self.ws.column_dimensions[col].width = width


def _exam1(path: Path) -> dict:
    wb = Workbook()
    ws = wb.active
    ws.title = "Facture"
    w = _W(ws)
    w.widths(A=2, B=8, C=42, D=16, E=16)
    w("B2", "FACTURE", None, bold=True, size=24, merge="C2")
    w("D2", "Atelier Lumière & Bois SAS", "VENDOR_NAME", bold=True, align="right", merge="E2")
    w("D3", "14 rue des Tanneurs", "VENDOR_ADDRESS", inst=100, align="right", merge="E3")
    w("D4", "69002 Lyon", "VENDOR_ADDRESS", inst=100, align="right", merge="E4")
    w("D5", "Tél. 04 78 22 19 63", None, align="right", merge="E5")
    w("B7", "FACTURER À", None, bold=True, merge="C7")
    w("D7", "EXPÉDIER À", None, bold=True, merge="E7")
    w("B8", "Hôtel Les Terrasses du Parc", "CUSTOMER_NAME", merge="C8")
    w("D8", "M. Karim Haddad — service technique", None, merge="E8")
    w("B9", "7 avenue Foch", "CUSTOMER_ADDRESS", inst=200, merge="C9")
    w("D9", "Quai de livraison, 9 rue Molière", None, merge="E9")
    w("B10", "69006 Lyon", "CUSTOMER_ADDRESS", inst=200, merge="C10")
    w("D10", "69006 Lyon", None, merge="E10")
    w("B12", "N° DE FACTURE", None, bold=True, merge="C12")
    w("D12", "ALB-2026-0147", "INVOICE_NUMBER", align="right", merge="E12")
    w("B13", "DATE", None, bold=True, merge="C13")
    w("D13", date(2026, 11, 18), "DATE", fmt="dd/mm/yyyy", merge="E13")
    w("B14", "ÉCHÉANCE", None, bold=True, merge="C14")
    w("D14", date(2026, 12, 18), "DUE_DATE", fmt="dd/mm/yyyy", merge="E14")
    for col, head in zip("BCDE", ["QTÉ", "DESCRIPTION", "PRIX UNITAIRE", "MONTANT"], strict=True):
        w(f"{col}16", head, None, bold=True, fill="D9E1F2", align="center")
    rows = [
        (12, "Applique murale chêne massif, finition huilée", 89.0),
        (4, "Table basse noyer 120 x 60 cm", 465.0),
        (30, "Ampoule LED filament E27 2700K", 6.9),
        (1, "Pose et raccordement sur site (forfait)", 380.0),
    ]
    for i, (q, desc, pu) in enumerate(rows):
        r = 17 + i
        w(f"B{r}", q, "ITEM_QTY", align="center")
        w(f"C{r}", desc, "ITEM_DESC")
        w(f"D{r}", pu, "ITEM_UNIT_PRICE", fmt="#,##0.00 €")
        w(f"E{r}", f"=B{r}*D{r}", "ITEM_PRICE", fmt="#,##0.00 €")
    w("D22", "Sous-total", None, align="right")
    w("E22", "=SUM(E17:E20)", "SUBTOTAL", fmt="#,##0.00 €")
    w("D23", "Taux de TVA", None, align="right")
    w("E23", 0.2, None, fmt="0%")
    w("D24", "TVA", None, align="right")
    w("E24", "=E22*E23", "TAX", fmt="#,##0.00 €")
    w("D25", "Frais de port", None, align="right")
    w("E25", 45, None, fmt="#,##0.00 €")
    w("D26", "TOTAL", None, bold=True, align="right")
    w("E26", "=E22+E24+E25", "TOTAL", fmt="#,##0.00 €", bold=True)
    w(
        "B28",
        "Merci de votre confiance ! Paiement par virement : FR76 3000 4012 3400 0123 4567 890",
        None,
        merge="E28",
    )
    wb.save(str(path))
    return {ws.title: w.labels}


def _exam2(path: Path) -> dict:
    wb = Workbook()
    ws = wb.active
    ws.title = "Décompte"
    w = _W(ws)
    w.widths(A=6, B=30, C=18, D=6, E=9, F=13, G=15, H=12)
    ws.column_dimensions["H"].hidden = True  # colonne de calcul masquée
    w("A1", "ENTREPRISE BENKIRANE TRAVAUX", "VENDOR_NAME", bold=True, size=14, merge="C1")
    w("A2", "Bâtiment — Génie civil — Aménagement", None, merge="C2")
    w("A3", "Zone Industrielle Sidi Ghanem, Lot 212", "VENDOR_ADDRESS", inst=100, merge="C3")
    w("A4", "40110 Marrakech", "VENDOR_ADDRESS", inst=100, merge="C4")
    w(
        "E1",
        "FACTURE N° 37/2026",
        None,
        bold=True,
        size=14,
        merge="G1",
        segs=[("FACTURE N°", None), ("37/2026", "INVOICE_NUMBER")],
    )
    w(
        "E2",
        "Marrakech, le 30/10/2026",
        None,
        merge="G2",
        segs=[("Marrakech, le", None), ("30/10/2026", "DATE")],
    )
    w("E4", "Maître d'ouvrage :", None, bold=True, merge="G4")
    w("E5", "Riad Dar Zitoun SARL", "CUSTOMER_NAME", merge="G5")
    w("E6", "Derb Sidi Bouloukat n° 18, Médina", "CUSTOMER_ADDRESS", inst=200, merge="G6")
    w("E7", "40000 Marrakech", "CUSTOMER_ADDRESS", inst=200, merge="G7")
    w("A9", "Objet : travaux de réhabilitation — situation n° 2", None, merge="G9")
    for col, head in zip(
        "ABDEFG", ["N°", "Désignation des ouvrages", "U", "Qté", "P.U. (DH)", "Montant (DH)"], strict=True
    ):
        w(f"{col}11", head, None, bold=True, align="center", fill="EEEEEE")
    ws.merge_cells("B11:C11")
    r = 12
    lots = [
        (
            "LOT 1 : GROS ŒUVRE",
            [
                ("1.1", "Démolition de cloisons en briques y compris évacuation", "m²", 64, 85.0),
                ("1.2", "Béton armé pour linteaux et chaînages", "m³", 3.5, 2400.0),
            ],
        ),
        (
            "LOT 2 : REVÊTEMENTS",
            [
                ("2.1", "Zellige fait main posé au mortier de chaux", "m²", 42, 650.0),
                ("2.2", "Tadelakt sur murs de salle d'eau", "m²", 28, 420.0),
                ("2.3", "Plinthes en marbre de Taza", "ml", 55, 95.0),
            ],
        ),
    ]
    item_rows = []
    for title, items in lots:
        w(f"A{r}", title, None, bold=True, merge=f"G{r}")
        r += 1
        start = r
        for n, desc, u, q, pu in items:
            w(f"A{r}", n, None, align="center")
            w(f"B{r}", desc, "ITEM_DESC", wrap=True, merge=f"C{r}")
            ws.row_dimensions[r].height = 30
            w(f"D{r}", u, None, align="center")
            w(f"E{r}", q, "ITEM_QTY", fmt="0.00" if q != int(q) else "General")
            w(f"F{r}", pu, "ITEM_UNIT_PRICE", fmt="#,##0.00")
            w(f"G{r}", f"=E{r}*F{r}", "ITEM_PRICE", fmt="#,##0.00")
            w(f"H{r}", f"=G{r}*0.2", None, fmt="#,##0.00")
            item_rows.append(r)
            r += 1
        w(f"B{r}", f"Sous-total {title.split(':')[0].strip().lower()}", None, merge=f"F{r}", align="right")
        w(f"G{r}", f"=SUM(G{start}:G{r - 1})", None, fmt="#,##0.00")
        r += 1
    r += 1
    sums = "+".join(f"G{x}" for x in item_rows)
    w(f"E{r}", "MONTANT HT", None, bold=True, merge=f"F{r}")
    w(f"G{r}", f"={sums}", "SUBTOTAL", fmt="#,##0.00")
    w(f"E{r + 1}", "TVA 20 %", None, merge=f"F{r + 1}")
    w(f"G{r + 1}", f"=ROUND(G{r}*20%,2)", "TAX", fmt="#,##0.00")
    w(f"E{r + 2}", "MONTANT TTC", None, bold=True, merge=f"F{r + 2}")
    w(f"G{r + 2}", f"=G{r}+G{r + 1}", "TOTAL", fmt='#,##0.00 "DH"', bold=True)
    w(
        f"A{r + 4}",
        "Arrêtée la présente facture à la somme de : soixante-neuf mille sept cent cinquante dirhams TTC.",
        None,
        merge=f"G{r + 4}",
    )
    w(
        f"A{r + 6}",
        "ICE : 001562378000041 — RC : 98231 — IF : 40518823 — Patente : 45127790",
        None,
        size=8,
        merge=f"G{r + 6}",
    )
    wb.save(str(path))
    return {ws.title: w.labels}


def _exam3(path: Path) -> dict:
    wb = Workbook()
    ws = wb.active
    ws.title = "Novembre 2026"
    w = _W(ws)
    w.widths(A=24, B=34, C=10, D=14, E=15, F=5)
    w("A1", "NOVADATA CONSULTING", "VENDOR_NAME", bold=True, size=16, merge="B1")
    w("A2", "Conseil en data & intelligence artificielle", None, merge="B2")
    w("D1", "FACTURE", None, bold=True, size=18, align="right", merge="E1")
    w("A4", "Facture n°", None, bold=True, fill="F2F2F2")
    w("B4", "ND-1126-04", "INVOICE_NUMBER")
    w("A5", "Date de facturation", None, bold=True, fill="F2F2F2")
    w("B5", date(2026, 11, 30), "DATE", fmt="d mmmm yyyy", align="left")
    w("A6", "Payable au plus tard le", None, bold=True, fill="F2F2F2")
    w("B6", date(2026, 12, 30), "DUE_DATE", fmt="d mmmm yyyy", align="left")
    w("A7", "Client", None, bold=True, fill="F2F2F2")
    w("B7", "Groupe Atlas Assurances SA", "CUSTOMER_NAME")
    w("A8", "Adresse client", None, bold=True, fill="F2F2F2")
    w(
        "B8",
        "Tour Crystal 2, Boulevard Sidi Mohammed Ben Abdellah, Casablanca Marina",
        "CUSTOMER_ADDRESS",
        wrap=True,
    )
    ws.row_dimensions[8].height = 30
    w("A9", "Période", None, bold=True, fill="F2F2F2")
    w("B9", "du 01/11/2026 au 30/11/2026", None)
    w("D4", "Émetteur :", None, bold=True)
    w("D5", "12, rue Ibn Battouta, 4e étage", "VENDOR_ADDRESS", inst=100, merge="E5")
    w("D6", "Quartier Gauthier, 20060 Casablanca", "VENDOR_ADDRESS", inst=100, merge="E6")
    w("D7", "ICE 002345118000072", None, merge="E7")
    for col, head in zip(
        "ABCDE", ["Consultant", "Mission", "Heures", "Taux horaire", "Total HT"], strict=True
    ):
        w(f"{col}11", head, None, bold=True, align="center", fill="DDEBF7")
    rows = [
        ("Salma Bennani (Data Scientist)", "Modèle de prévision de sinistralité", 62, 650.0),
        ("Youssef Amrani (Data Engineer)", "Pipeline d'ingestion et qualité des données", 48, 550.0),
        ("Salma Bennani (Data Scientist)", "Ateliers de restitution avec la direction", 6, 650.0),
    ]
    for i, (who, mission, h, rate) in enumerate(rows):
        r = 12 + i
        w(f"A{r}", who, None)
        w(f"B{r}", mission, "ITEM_DESC")
        w(f"C{r}", h, "ITEM_QTY", align="center")
        w(f"D{r}", rate, "ITEM_UNIT_PRICE", fmt="#,##0.00")
        w(f"E{r}", f"=C{r}*D{r}", "ITEM_PRICE", fmt="#,##0.00")
    w("D16", "Total HT", None, bold=True)
    w("E16", "=SUM(E12:E14)", "SUBTOTAL", fmt="#,##0.00")
    w("F16", "DH", None)
    w("D17", "TVA (20%)", None)
    w("E17", "=E16*0.2", "TAX", fmt="#,##0.00")
    w("F17", "DH", None)
    w("D18", "Total TTC", None, bold=True)
    w("E18", "=E16+E17", "TOTAL", fmt="#,##0.00", bold=True)
    w("F18", "DH", "CURRENCY")
    w("A20", "Règlement par virement — RIB : 230 780 4512378211004589 63 (CIH Bank)", None, merge="E20")
    wb.save(str(path))
    return {ws.title: w.labels}


def _exam4(path: Path) -> dict:
    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    w = _W(ws)
    w.widths(A=12, B=40, C=7, D=12, E=7, F=12, G=12)
    small = 9
    w(
        "A1",
        "Société : PHARMA-DISTRIB DU NORD SARL",
        None,
        bold=True,
        size=small,
        merge="D1",
        segs=[("Société :", None), ("PHARMA-DISTRIB DU NORD SARL", "VENDOR_NAME")],
    )
    w(
        "E1",
        "Document : FACTURE FV26-00981",
        None,
        size=small,
        merge="G1",
        segs=[("Document : FACTURE", None), ("FV26-00981", "INVOICE_NUMBER")],
    )
    w(
        "A2",
        "Adresse : Route de Tétouan km 6, 90000 Tanger",
        None,
        size=small,
        merge="D2",
        segs=[("Adresse :", None), ("Route de Tétouan km 6, 90000 Tanger", "VENDOR_ADDRESS")],
    )
    w(
        "E2",
        "Date pièce : 02/12/2026",
        None,
        size=small,
        merge="G2",
        segs=[("Date pièce :", None), ("02/12/2026", "DATE")],
    )
    w(
        "A3",
        "Tiers : C00412 - PHARMACIE AL AMAL",
        None,
        size=small,
        merge="D3",
        segs=[("Tiers : C00412 -", None), ("PHARMACIE AL AMAL", "CUSTOMER_NAME")],
    )
    w(
        "E3",
        "Échéance : 01/01/2027",
        None,
        size=small,
        merge="G3",
        segs=[("Échéance :", None), ("01/01/2027", "DUE_DATE")],
    )
    w(
        "A4",
        "Adr. tiers : 45 avenue Mohammed V, 93000 Tétouan",
        None,
        size=small,
        merge="D4",
        segs=[("Adr. tiers :", None), ("45 avenue Mohammed V, 93000 Tétouan", "CUSTOMER_ADDRESS")],
    )
    for col, head in zip(
        "ABCDEFG",
        ["Code article", "Libellé", "Qté", "PU HT", "TVA", "Montant HT", "Montant TTC"],
        strict=True,
    ):
        w(f"{col}6", head, None, bold=True, size=small)
    rows = [
        ("PH-10233", "Paracétamol 500 mg B/20", 120, 9.8, 0.07),
        ("PH-20871", "Sérum physiologique 5 ml x 40", 60, 18.5, 0.07),
        ("PA-55102", "Thermomètre électronique flexible", 15, 42.0, 0.2),
        ("PA-55340", "Gants d'examen latex taille M (x100)", 25, 54.0, 0.2),
    ]
    for i, (code, lib, q, pu, vat) in enumerate(rows):
        r = 7 + i
        w(f"A{r}", code, None, size=small)
        w(f"B{r}", lib, "ITEM_DESC", size=small)
        w(f"C{r}", q, "ITEM_QTY", size=small)
        w(f"D{r}", pu, "ITEM_UNIT_PRICE", fmt="0.00", size=small)
        w(f"E{r}", vat, None, fmt="0%", size=small)
        w(f"F{r}", f"=C{r}*D{r}", "ITEM_PRICE", fmt="0.00", size=small)
        w(f"G{r}", f"=F{r}*(1+E{r})", None, fmt="0.00", size=small)
    w("E12", "Total HT", None, size=small, merge="F12")
    w("G12", "=SUM(F7:F10)", "SUBTOTAL", fmt="0.00", size=small)
    w("E13", "Total TVA", None, size=small, merge="F13")
    w("G13", "=SUM(G7:G10)-G12", "TAX", fmt="0.00", size=small)
    w("E14", "Total TTC (MAD)", None, bold=True, size=small, merge="F14")
    w("G14", "=G12+G13", "TOTAL", fmt="0.00", bold=True, size=small)
    ws2 = wb.create_sheet("Règlement")
    w2 = _W(ws2)
    w2.widths(A=60)
    w2("A1", "Mode de règlement : effet à 30 jours", None)
    w2("A2", "Banque : Attijariwafa bank — Agence Tanger Port", None)
    wb.save(str(path))
    return {ws.title: w.labels, ws2.title: w2.labels}


EXAMS = [("bureautique", _exam1), ("btp", _exam2), ("temps-passe", _exam3), ("export-compta", _exam4)]


def build_exam(out_dir: str | Path) -> list[Document]:
    """Recrée les 4 fichiers et renvoie les documents relus et étiquetés (vérité terrain)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    docs = []
    for name, make in EXAMS:
        path = out_dir / f"examen-{name}.xlsx"
        labels = make(path)
        doc = parse_xlsx(path, doc_id=f"exam-xlsx-{name}", split="test", source="exam-xlsx")
        bad = label_document(doc, labels)
        if bad:
            raise RuntimeError(f"{name} : {bad} cellule(s) mal découpée(s)")
        docs.append(doc)
    return docs
