"""Examen Word : 4 factures .docx écrites À LA MAIN, avec des mises en page que le générateur ne fait pas.

1. modèle « Word classique » : fournisseur dans l'en-tête Word avec SIRET après une tabulation, cadres
   ÉMETTEUR / DESTINATAIRE dont les lignes sont des retours à la ligne (Maj+Entrée) dans UN paragraphe,
   conditions en liste ;
2. honoraires marocains : « Casablanca, le … » à droite, « À l'attention de », en-tête du tableau sur deux
   lignes (cases fusionnées verticalement), totaux dans le tableau, adresse dans le pied de page ;
3. facture de freelance en deux colonnes : un grand tableau sans bordure, colonne gauche étroite
   (fournisseur, banque), colonne droite (client, numéro, articles dans un tableau DANS le tableau) ;
4. quittance / facture de location SANS tableau : lignes d'articles alignées par tabulations.

Les étiquettes sont posées en écrivant (comme plusFacteurs_labels.json pour le PDF). Les fichiers sont
recréés à chaque examen dans data/exam/word/.
"""

from __future__ import annotations

from pathlib import Path

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from veridoc.parsers.docx import parse_docx
from veridoc.schema import Document
from veridoc.synth.docx_pro import Writer, label_words

O = None  # noqa: E741  (lisibilité : « pas de champ »)


def _setup(w: Writer, size: float = 10, margin: float = 2.0):
    w.d.styles["Normal"].font.size = Pt(size)
    w.d.styles["Normal"].paragraph_format.space_after = Pt(2)
    s = w.d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(margin)
    s.top_margin = s.bottom_margin = Cm(2)
    return 21 - 2 * margin


def _header(w: Writer, lines, tabs=None):
    hdr = w.d.sections[0].header
    hdr.is_linked_to_previous = False
    for k, (segs, kw) in enumerate(lines):
        p = hdr.paragraphs[0] if k == 0 else hdr.add_paragraph()
        for pos, kind in tabs or []:
            p.paragraph_format.tab_stops.add_tab_stop(Cm(pos), kind)
        w._runs(p, segs, **kw)
        w._record(f"en-tête §{k + 1}", segs)


def _footer(w: Writer, lines):
    ftr = w.d.sections[0].footer
    ftr.is_linked_to_previous = False
    for k, segs in enumerate(lines):
        p = ftr.paragraphs[0] if k == 0 else ftr.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        w._runs(p, segs, size=8)
        w._record(f"pied §{k + 1}", segs)


def _exam1(path: Path) -> Writer:
    w = Writer(None)
    avail = _setup(w, 10, 2.2)
    i = w.inst
    _header(
        w,
        [
            (
                [
                    ("Imprimerie Garonne & Fils", "VENDOR_NAME", i()),
                    ("\t", O, 0),
                    ("SIRET 532 118 904 00027", O, 0),
                ],
                {"bold": True, "size": 12},
            )
        ],
        tabs=[(avail, WD_TAB_ALIGNMENT.RIGHT)],
    )
    w.para([("FACTURE", O, 0)], align="center", size=20, bold=True)
    w.para([("N° 2026-0412", O, 0)], align="center")
    w.labels["§2"] = [("N°", O, 0), ("2026-0412", "INVOICE_NUMBER", i())]
    w.para([("Toulouse, le", O, 0), ("3 novembre 2026", "DATE", i())], align="right")
    t, tno = w.table(2, 2, [avail / 2, avail / 2], borders=True)
    w.cell(t, tno, 0, 0, [("ÉMETTEUR", O, 0)], bold=True)
    w.cell(t, tno, 0, 1, [("DESTINATAIRE", O, 0)], bold=True)
    for c in (0, 1):
        w.shade(t.cell(0, c), "E7E6E6")
    a = i()
    w.cell(
        t,
        tno,
        1,
        0,
        [
            ("Imprimerie Garonne & Fils", "VENDOR_NAME", i()),
            ("\n", O, 0),
            ("18 allées Jean Jaurès", "VENDOR_ADDRESS", a),
            ("\n", O, 0),
            ("31000 Toulouse", "VENDOR_ADDRESS", a),
            ("\n", O, 0),
            ("05 61 22 47 90", O, 0),
        ],
    )
    b = i()
    w.cell(
        t,
        tno,
        1,
        1,
        [
            ("Association Les Amis du Canal", "CUSTOMER_NAME", i()),
            ("\n", O, 0),
            ("Maison des associations, 3 place Guy Hersant", "CUSTOMER_ADDRESS", b),
            ("\n", O, 0),
            ("31400 Toulouse", "CUSTOMER_ADDRESS", b),
        ],
    )
    w.empty()
    rows = [
        ("Flyers A5 recto-verso, papier 135 g", "2500", "0,12", "300,00"),
        ("Affiches A2 quadrichromie", "40", "4,50", "180,00"),
        ("Kakémono 85 x 200 cm avec structure", "2", "89,00", "178,00"),
    ]
    t, tno = w.table(1 + len(rows), 5, [7.4, 2.2, 2.8, 1.6, 2.6], borders=True)
    for j, hd in enumerate(["Description", "Quantité", "Prix unitaire HT", "TVA", "Total HT"]):
        w.cell(t, tno, 0, j, [(hd, O, 0)], bold=True, align="center")
    for r, (desc, q, pu, tot) in enumerate(rows, start=1):
        w.cell(t, tno, r, 0, [(desc, "ITEM_DESC", i())])
        w.cell(t, tno, r, 1, [(q, "ITEM_QTY", i())], align="right")
        w.cell(t, tno, r, 2, [(pu, "ITEM_UNIT_PRICE", i()), ("€", O, 0)], align="right")
        w.cell(t, tno, r, 3, [("20 %", O, 0)], align="center")
        w.cell(t, tno, r, 4, [(tot, "ITEM_PRICE", i()), ("€", O, 0)], align="right")
    w.empty()
    t, tno = w.table(3, 2, [3.6, 3.0], align="right", borders=True)
    for r, (lab, val, f) in enumerate(
        [("Total HT", "658,00", "SUBTOTAL"), ("TVA 20 %", "131,60", "TAX"), ("Total TTC", "789,60", "TOTAL")]
    ):
        w.cell(t, tno, r, 0, [(lab, O, 0)], bold=f == "TOTAL")
        w.cell(
            t,
            tno,
            r,
            1,
            [(val, f, i()), ("€", "CURRENCY" if f == "TOTAL" else O, i())],
            align="right",
            bold=f == "TOTAL",
        )
    w.empty()
    w.para([("Conditions :", O, 0)], bold=True)
    for line in [
        "Paiement à 30 jours à compter de la date de facture.",
        "Pénalités de retard : trois fois le taux d'intérêt légal.",
        "Indemnité forfaitaire pour frais de recouvrement : 40 €.",
    ]:
        p = w.para([("•", O, 0), ("\t", O, 0), (line, O, 0)], indent=0.6, tabs=[(0.6, WD_TAB_ALIGNMENT.LEFT)])
        p.paragraph_format.first_line_indent = Cm(-0.6)
    w.d.save(str(path))
    return w


def _exam2(path: Path) -> Writer:
    w = Writer(None)
    avail = _setup(w, 10, 2.0)
    i = w.inst
    w.para([("CABINET ALAMI CONSEIL & AUDIT", "VENDOR_NAME", i())], size=15, bold=True)
    w.para([("Expertise comptable — Commissariat aux comptes", O, 0)], size=9)
    w.para([("Casablanca, le", O, 0), ("14/11/2026", "DATE", i())], align="right")
    w.empty()
    w.para([("NOTE D'HONORAIRES N°", O, 0), ("NH-118/2026", "INVOICE_NUMBER", i())], bold=True, size=12)
    w.empty()
    w.para([("À l'attention de :", O, 0)], indent=9.0, space_after=0)
    w.para(
        [("Société Chérifienne des Conserves SA", "CUSTOMER_NAME", i())], indent=9.0, bold=True, space_after=0
    )
    c = i()
    w.para([("Quartier Industriel, Route de Safi km 3", "CUSTOMER_ADDRESS", c)], indent=9.0, space_after=0)
    w.para([("46000 Safi", "CUSTOMER_ADDRESS", c)], indent=9.0)
    w.empty()
    t, tno = w.table(7, 4, [8.0, 2.2, 3.0, 3.8], borders=True)
    # en-tête sur deux lignes : « Mission » et « Montant HT (DH) » fusionnés verticalement
    t.cell(0, 0).merge(t.cell(1, 0))
    t.cell(0, 3).merge(t.cell(1, 3))
    t.cell(0, 1).merge(t.cell(0, 2))
    w.cell(t, tno, 0, 0, [("Mission", O, 0)], bold=True, align="center")
    w.cell(t, tno, 0, 1, [("Temps passé", O, 0)], bold=True, align="center")
    w.cell(t, tno, 0, 3, [("Montant HT (DH)", O, 0)], bold=True, align="center")
    w.cell(t, tno, 1, 1, [("Jours", O, 0)], bold=True, align="center")
    w.cell(t, tno, 1, 2, [("Tarif / jour", O, 0)], bold=True, align="center")
    rows = [
        ("Révision des comptes annuels de l'exercice 2025", "6", "4 500,00", "27 000,00"),
        ("Assistance à la déclaration de l'impôt sur les sociétés", "2", "4 500,00", "9 000,00"),
    ]
    for r, (desc, q, pu, tot) in enumerate(rows, start=2):
        w.cell(t, tno, r, 0, [(desc, "ITEM_DESC", i())])
        w.cell(t, tno, r, 1, [(q, "ITEM_QTY", i())], align="center")
        w.cell(t, tno, r, 2, [(pu, "ITEM_UNIT_PRICE", i())], align="right")
        w.cell(t, tno, r, 3, [(tot, "ITEM_PRICE", i())], align="right")
    for r, (lab, val, f) in enumerate(
        [
            ("Total hors taxes", "36 000,00", "SUBTOTAL"),
            ("TVA au taux de 20 %", "7 200,00", "TAX"),
            ("Total TTC à payer", "43 200,00", "TOTAL"),
        ],
        start=4,
    ):
        t.cell(r, 0).merge(t.cell(r, 2))
        w.cell(t, tno, r, 0, [(lab, O, 0)], align="right", bold=f == "TOTAL")
        w.cell(t, tno, r, 3, [(val, f, i())], align="right", bold=f == "TOTAL")
    w.empty()
    w.para(
        [
            (
                "Arrêtée la présente note d'honoraires à la somme de quarante-trois mille deux cents dirhams "
                "TTC.",
                O,
                0,
            )
        ]
    )
    w.para([("Règlement par virement au compte n° 011 780 0000123456789012 34 (BMCE Bank).", O, 0)])
    _footer(
        w,
        [
            [("ICE : 001845672000019 — IF : 15288731 — Patente : 35710264", O, 0)],
            [("Siège : 27 boulevard Moulay Youssef, 20070 Casablanca", O, 0)],
        ],
    )
    w.labels["pied §2"] = [
        ("Siège :", O, 0),
        ("27 boulevard Moulay Youssef, 20070 Casablanca", "VENDOR_ADDRESS", i()),
    ]
    w.d.save(str(path))
    _ = avail
    return w


def _no_borders(t):
    tblPr = t._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblPr.append(borders)


def _exam3(path: Path) -> Writer:
    w = Writer(None)
    _setup(w, 9.5, 1.5)
    i = w.inst
    t, tno = w.table(1, 2, [5.2, 12.8], borders=False)
    _no_borders(t)
    w.shade(t.cell(0, 0), "F2F2F2")
    left = [
        ([("Léa Marchetti", "VENDOR_NAME", i())], {"bold": True, "size": 13}),
        ([("Développeuse web freelance", O, 0)], {"size": 8.5}),
    ]
    a = i()
    left += [
        ([("9 rue de la Loge", "VENDOR_ADDRESS", a)], {}),
        ([("13002 Marseille", "VENDOR_ADDRESS", a)], {}),
        ([("lea.marchetti@exemple.fr", O, 0)], {"size": 8.5}),
        ([("SIRET 889 301 245 00012", O, 0)], {"size": 8.5}),
        ([("Coordonnées bancaires", O, 0)], {"bold": True}),
        ([("IBAN FR76 1027 8089 0000 0201 4580 133", O, 0)], {"size": 8.5}),
        ([("TVA non applicable, art. 293 B du CGI", O, 0)], {"size": 8.5}),
    ]
    for segs, kw in left:
        w.cell(t, tno, 0, 0, segs, **kw)
    right = t.cell(0, 1)
    src = f"T{tno}.L1.C2"
    b = i()
    for segs, kw in [
        ([("FACTURE", O, 0)], {"bold": True, "size": 18}),
        ([("Facture n°", O, 0), ("LM-2026-031", "INVOICE_NUMBER", i())], {}),
        ([("Date :", O, 0), ("28/11/2026", "DATE", i())], {}),
        ([("Échéance :", O, 0), ("28/12/2026", "DUE_DATE", i())], {}),
        ([("Client", O, 0)], {"bold": True}),
        ([("Studio Calanques Production SAS", "CUSTOMER_NAME", i())], {}),
        ([("40 boulevard Longchamp, 13001 Marseille", "CUSTOMER_ADDRESS", b)], {}),
    ]:
        p = right.add_paragraph()
        w._runs(p, segs, **kw)
        w._record(src, segs)
    first = right.paragraphs[0]
    first._p.getparent().remove(first._p)
    inner = right.add_table(rows=4, cols=4)
    inner.style = w.d.styles["Table Grid"]
    for gc, wd in zip(inner._tbl.tblGrid.findall(qn("w:gridCol")), [6.4, 1.6, 2.2, 2.2], strict=True):
        gc.set(qn("w:w"), str(int(wd / 2.54 * 1440)))
    isrc = f"{src}.T1"
    rows = [
        ("Prestation", "Jours", "TJM", "Total"),
        ("Refonte du site vitrine (WordPress)", "8", "420,00", "3 360,00"),
        ("Intégration du module de réservation", "3", "420,00", "1 260,00"),
        ("Formation de l'équipe à l'administration", "1", "380,00", "380,00"),
    ]
    fields = [O, "ITEM_DESC", "ITEM_QTY", "ITEM_UNIT_PRICE", "ITEM_PRICE"]
    for r, row in enumerate(rows):
        for c, txt in enumerate(row):
            f = O if r == 0 else fields[c + 1] if c > 0 else "ITEM_DESC"
            if r > 0 and c == 1:
                f = "ITEM_QTY"
            segs = [(txt, f, i() if f else 0)]
            p = inner.cell(r, c).paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if c > 0 else WD_ALIGN_PARAGRAPH.LEFT
            w._runs(p, segs, bold=r == 0)
            w._record(f"{isrc}.L{r + 1}.C{c + 1}", segs)
    after = right.add_paragraph()
    after.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    segs = [("Total à payer :", O, 0), ("5 000,00", "TOTAL", i()), ("€", "CURRENCY", i())]
    w._runs(after, segs, bold=True, size=11)
    w._record(src, segs)
    w.d.save(str(path))
    return w


def _exam4(path: Path) -> Writer:
    w = Writer(None)
    avail = _setup(w, 10.5, 2.5)
    i = w.inst
    w.para([("SCI Les Orangers", "VENDOR_NAME", i())], bold=True, size=14)
    a = i()
    w.para(
        [
            ("Résidence Al Andalous, Imm. 4", "VENDOR_ADDRESS", a),
            ("—", O, 0),
            ("10090 Rabat", "VENDOR_ADDRESS", a),
        ],
        size=9,
    )
    w.empty()
    w.para([("FACTURE DE LOYER", O, 0)], align="center", bold=True, size=14)
    w.para([("Période : décembre 2026", O, 0)], align="center")
    w.empty()
    tabs = [(4.5, WD_TAB_ALIGNMENT.LEFT)]
    w.para(
        [("Facture n°", O, 0), ("\t", O, 0), ("LOY-2026-12-07", "INVOICE_NUMBER", i())],
        tabs=tabs,
        space_after=0,
    )
    w.para([("Émise le", O, 0), ("\t", O, 0), ("01/12/2026", "DATE", i())], tabs=tabs, space_after=0)
    w.para(
        [("Payable avant le", O, 0), ("\t", O, 0), ("05/12/2026", "DUE_DATE", i())], tabs=tabs, space_after=0
    )
    w.para(
        [("Locataire", O, 0), ("\t", O, 0), ("Pharmacie Ibn Sina", "CUSTOMER_NAME", i())],
        tabs=tabs,
        space_after=0,
    )
    w.para(
        [
            ("Local loué", O, 0),
            ("\t", O, 0),
            ("Local n° 3, 112 avenue Mohammed VI, 10170 Rabat", "CUSTOMER_ADDRESS", i()),
        ],
        tabs=tabs,
    )
    w.empty()
    item_tabs = [
        (9.0, WD_TAB_ALIGNMENT.RIGHT),
        (12.0, WD_TAB_ALIGNMENT.RIGHT),
        (avail, WD_TAB_ALIGNMENT.RIGHT),
    ]
    w.para(
        [
            ("Désignation", O, 0),
            ("\t", O, 0),
            ("Qté", O, 0),
            ("\t", O, 0),
            ("Prix", O, 0),
            ("\t", O, 0),
            ("Montant", O, 0),
        ],
        tabs=item_tabs,
        bold=True,
    )
    for desc, q, pu, tot in [
        ("Loyer mensuel du local commercial", "1", "9 500,00", "9 500,00"),
        ("Charges de copropriété", "1", "650,00", "650,00"),
        ("Place de parking couverte", "2", "400,00", "800,00"),
    ]:
        w.para(
            [
                (desc, "ITEM_DESC", i()),
                ("\t", O, 0),
                (q, "ITEM_QTY", i()),
                ("\t", O, 0),
                (pu, "ITEM_UNIT_PRICE", i()),
                ("\t", O, 0),
                (tot, "ITEM_PRICE", i()),
            ],
            tabs=item_tabs,
            space_after=0,
        )
    w.empty()
    tot_tabs = [(avail, WD_TAB_ALIGNMENT.RIGHT)]
    for lab, val, f in [
        ("Total HT", "10 950,00", "SUBTOTAL"),
        ("TVA 20 %", "2 190,00", "TAX"),
        ("Total TTC", "13 140,00", "TOTAL"),
    ]:
        segs = [(lab, O, 0), ("\t", O, 0), (val, f, i())]
        if f == "TOTAL":
            segs.append(("DH", "CURRENCY", i()))
        w.para(segs, tabs=tot_tabs, indent=8.0, bold=f == "TOTAL", space_after=0)
    w.empty()
    w.para([("Merci d'effectuer le règlement par virement en indiquant le numéro de facture.", O, 0)], size=9)
    w.d.save(str(path))
    return w


EXAMS = [("classique", _exam1), ("honoraires", _exam2), ("freelance", _exam3), ("location", _exam4)]


def build_exam(out_dir: str | Path) -> list[Document]:
    """Recrée les 4 fichiers et renvoie les documents relus et étiquetés (vérité terrain)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    docs = []
    for name, make in EXAMS:
        path = out_dir / f"examen-{name}.docx"
        w = make(path)
        doc = parse_docx(path, doc_id=f"exam-docx-{name}", split="test", source="exam-docx")
        bad = label_words(doc, w.labels)
        if bad:
            raise RuntimeError(f"{name} : {bad} paragraphe(s) / case(s) mal découpé(s)")
        docs.append(doc)
    return docs


__all__ = ["build_exam", "WD_TABLE_ALIGNMENT"]
