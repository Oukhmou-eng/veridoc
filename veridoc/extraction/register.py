"""Mode registre (v12) : un fichier Excel où chaque LIGNE est une facture (export comptable, registre
d'achats / de ventes, journal…). Ici, pas besoin du modèle de mise en page : chaque valeur a déjà sa
colonne. Il faut :

1. trouver la ligne d'en-tête : beaucoup de textes courts, suivis de lignes remplies de la même façon ;
2. relier chaque colonne à un champ à partir de son titre (« Nom_Fournisseur », « Date d'émission »,
   « Montant TTC »…), puis VÉRIFIER avec les valeurs : une colonne « date » doit contenir des dates,
   une colonne « montant » des nombres ; sinon la colonne n'est pas retenue ;
3. lire ligne par ligne : une fiche par facture, chaque valeur avec sa case source (« Feuille!H12 ») ;
   les lignes de total (« TOTAL » en tête, identifiants vides) sont mises à part ; plusieurs lignes avec
   le même numéro de facture = une facture avec plusieurs articles.

Les colonnes non reconnues (ICE, pays, statut…) sont gardées telles quelles dans « autres ».
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from veridoc.extraction.normalize import normalize
from veridoc.parsers.xlsx import format_value, formula_values

INVOICE_FIELDS = [
    "INVOICE_NUMBER",
    "DATE",
    "DUE_DATE",
    "VENDOR_NAME",
    "VENDOR_ADDRESS",
    "CUSTOMER_NAME",
    "CUSTOMER_ADDRESS",
    "SUBTOTAL",
    "TAX",
    "TOTAL",
    "CURRENCY",
]
ITEM_FIELDS = ["ITEM_DESC", "ITEM_QTY", "ITEM_UNIT_PRICE", "ITEM_PRICE"]
DATE_FIELDS = {"DATE", "DUE_DATE"}
NUMBER_FIELDS = {"SUBTOTAL", "TAX", "TOTAL", "ITEM_QTY", "ITEM_UNIT_PRICE", "ITEM_PRICE"}

# (champ, mots qui doivent TOUS être dans le titre, mots interdits, score). Le meilleur score gagne.
RULES: list[tuple[str, list[str], list[str], float]] = [
    ("INVOICE_NUMBER", ["facture"], ["date", "interne", "type", "statut", "montant", "nombre"], 0.9),
    ("INVOICE_NUMBER", ["n", "facture"], ["date", "interne"], 1.0),
    ("INVOICE_NUMBER", ["num", "facture"], ["date", "interne"], 1.0),
    ("INVOICE_NUMBER", ["numero", "facture"], ["date", "interne"], 1.0),
    ("INVOICE_NUMBER", ["invoice"], ["date"], 0.9),
    ("INVOICE_NUMBER", ["n", "fact"], ["date"], 1.0),
    ("INVOICE_NUMBER", ["num", "fact"], ["date"], 1.0),
    ("INVOICE_NUMBER", ["n", "piece"], ["date"], 0.9),
    ("INVOICE_NUMBER", ["piece"], ["date", "type"], 0.7),
    ("INVOICE_NUMBER", ["facture", "interne"], [], 0.5),
    (
        "DATE",
        ["date"],
        [
            "echeance",
            "reception",
            "livraison",
            "paiement",
            "reglement",
            "limite",
            "due",
            "commande",
            "saisie",
        ],
        0.7,
    ),
    ("DATE", ["date", "facture"], ["echeance"], 1.0),
    ("DATE", ["date", "fact"], ["echeance"], 1.0),
    ("DATE", ["date", "emission"], [], 1.0),
    ("DATE", ["date", "piece"], [], 0.9),
    ("DUE_DATE", ["echeance"], [], 1.0),
    ("DUE_DATE", ["date", "limite"], [], 0.9),
    ("DUE_DATE", ["due"], [], 0.8),
    (
        "VENDOR_NAME",
        ["fournisseur"],
        [
            "id",
            "code",
            "ice",
            "if",
            "rc",
            "pays",
            "ville",
            "adresse",
            "tel",
            "email",
            "iban",
            "rib",
            "facture",
            "categorie",
        ],
        0.8,
    ),
    ("VENDOR_NAME", ["nom", "fournisseur"], [], 1.0),
    ("VENDOR_NAME", ["raison", "sociale"], ["client"], 0.8),
    ("VENDOR_NAME", ["vendeur"], ["id", "code"], 0.8),
    ("VENDOR_NAME", ["emetteur"], ["id", "code", "ice"], 0.8),
    ("VENDOR_ADDRESS", ["adresse", "fournisseur"], [], 1.0),
    (
        "CUSTOMER_NAME",
        ["client"],
        ["id", "code", "ice", "if", "pays", "ville", "adresse", "tel", "email"],
        0.8,
    ),
    ("CUSTOMER_NAME", ["nom", "client"], [], 1.0),
    ("CUSTOMER_NAME", ["tiers"], ["code", "id", "adresse"], 0.7),
    ("CUSTOMER_ADDRESS", ["adresse", "client"], [], 1.0),
    ("ITEM_DESC", ["description"], [], 0.9),
    ("ITEM_DESC", ["designation"], [], 1.0),
    ("ITEM_DESC", ["libelle"], ["code"], 0.9),
    ("ITEM_DESC", ["article"], ["code", "ref", "id"], 0.7),
    ("ITEM_QTY", ["quantite"], [], 1.0),
    ("ITEM_QTY", ["qte"], [], 1.0),
    ("ITEM_QTY", ["qty"], [], 1.0),
    ("ITEM_UNIT_PRICE", ["prix", "unitaire"], [], 1.0),
    ("ITEM_UNIT_PRICE", ["pu"], [], 0.9),
    ("ITEM_UNIT_PRICE", ["prix"], ["total"], 0.6),
    ("SUBTOTAL", ["ht"], ["unitaire", "frais", "transport", "port", "pu", "prix", "remise"], 0.8),
    ("SUBTOTAL", ["montant", "ht"], ["unitaire", "frais"], 1.0),
    ("SUBTOTAL", ["total", "ht"], [], 1.0),
    ("TAX", ["tva"], ["taux", "ttc", "ht", "%", "code"], 0.8),
    ("TAX", ["montant", "tva"], [], 1.0),
    ("TAX", ["total", "tva"], [], 1.0),
    ("TOTAL", ["ttc"], ["taux"], 1.0),
    ("TOTAL", ["net", "payer"], [], 1.0),
    ("TOTAL", ["montant", "total"], ["ht", "tva"], 0.8),
    ("CURRENCY", ["devise"], [], 1.0),
    ("CURRENCY", ["monnaie"], [], 1.0),
    ("CURRENCY", ["currency"], [], 1.0),
]


def header_words(text: str) -> list[str]:
    """« Nom_Fournisseur » -> ['nom', 'fournisseur'] ; « Date d'émission » -> ['date', 'd', 'emission']."""
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"([a-z])([A-Z])", r"\1 \2", t)
    t = t.replace("n°", "n ").replace("%", " % ")
    return [w for w in re.split(r"[^a-z0-9%]+", t) if w]


def match_header(text: str) -> tuple[str | None, float]:
    words = set(header_words(text))
    best, score = None, 0.0
    for fld, need, banned, s in RULES:
        if all(w in words for w in need) and not any(w in words for w in banned) and s > score:
            best, score = fld, s
    return best, score


@dataclass
class Value:
    text: str
    value: str | None
    cell: str


@dataclass
class Record:
    """Une facture du registre."""

    row: int  # première ligne (numéro Excel)
    fields: dict[str, Value] = field(default_factory=dict)
    items: list[dict[str, Value]] = field(default_factory=list)
    others: dict[str, str] = field(default_factory=dict)
    checks: list[str] = field(default_factory=list)  # contrôles : « HT + TVA = TTC : ok »…

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Register:
    sheet: str
    header_row: int
    columns: dict[str, dict]  # lettre -> {"titre", "champ", "score"}
    records: list[Record]
    totals: dict[str, str]  # ligne de total, si présente : champ -> texte


def _is_date(v) -> bool:
    return isinstance(v, datetime | date) or (isinstance(v, str) and normalize("DATE", v) is not None)


def _is_number(v) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, int | float):
        return True
    return isinstance(v, str) and normalize("TOTAL", v) is not None


def _find_header(rows: list[list]) -> int | None:
    """Index de la ligne d'en-tête : ≥ 4 textes non numériques, et ≥ 2 lignes suivantes remplies dans au
    moins 60 % de ses colonnes."""
    for i, row in enumerate(rows[:30]):
        cols = [j for j, v in enumerate(row) if isinstance(v, str) and v.strip() and not _is_number(v)]
        if len(cols) < 4:
            continue
        below = rows[i + 1 : i + 6]
        full = [
            r
            for r in below
            if sum(1 for j in cols if j < len(r) and r[j] not in (None, "")) >= 0.6 * len(cols)
        ]
        if len(full) >= 2:
            return i
    return None


def read_register(path: str | Path) -> Register | None:
    """Lit le premier registre trouvé dans le fichier (ou None si ce n'est pas un registre)."""
    path = Path(path)
    wb = load_workbook(str(path), data_only=True)
    computed = formula_values(path)
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        calc = computed.get(ws.title, {})
        values, cells = [], []
        for row in ws.iter_rows():
            values.append([c.value if c.value is not None else calc.get(c.coordinate) for c in row])
            cells.append(row)
        h = _find_header(values)
        if h is None:
            continue
        header = values[h]
        body = [
            (r, values[r]) for r in range(h + 1, len(values)) if any(v not in (None, "") for v in values[r])
        ]
        # 1) titres -> champs candidats, 2) vérification par le type des valeurs, 3) un champ = une colonne
        cand = []
        for j, title in enumerate(header):
            if not (isinstance(title, str) and title.strip()):
                continue
            fld, score = match_header(title)
            if fld is None:
                continue
            col_vals = [row[j] for _, row in body if j < len(row) and row[j] not in (None, "")]
            if col_vals:
                if fld in DATE_FIELDS:
                    ok = sum(map(_is_date, col_vals)) / len(col_vals)
                elif fld in NUMBER_FIELDS:
                    ok = sum(map(_is_number, col_vals)) / len(col_vals)
                elif fld == "CURRENCY":
                    ok = sum(1 for v in col_vals if isinstance(v, str) and len(v.strip()) <= 4) / len(
                        col_vals
                    )
                else:
                    ok = sum(1 for v in col_vals if isinstance(v, str) and not _is_number(v)) / len(col_vals)
                if ok < 0.8:
                    continue
                score *= ok
            cand.append((score, j, fld))
        chosen: dict[int, tuple[str, float]] = {}
        taken: set[str] = set()
        for score, j, fld in sorted(cand, key=lambda x: (-x[0], x[1])):
            if fld not in taken:
                chosen[j] = (fld, score)
                taken.add(fld)
        # une facture a aussi un tableau à en-tête (Désignation | Qté | PU…) : un REGISTRE a en plus des
        # colonnes de facture (numéro, date, fournisseur / client)
        if len(taken & {"INVOICE_NUMBER", "DATE", "DUE_DATE", "VENDOR_NAME", "CUSTOMER_NAME"}) < 2:
            continue
        columns = {}
        for j, title in enumerate(header):
            if title in (None, ""):
                continue
            letter = cells[h][j].column_letter
            fld, score = chosen.get(j, (None, 0.0))
            columns[letter] = {"titre": str(title), "champ": fld, "score": round(score, 2)}

        records: dict[str, Record] = {}
        parts: dict[str, dict[str, list[Value]]] = {}  # montants de chaque ligne d'une même facture
        order: list[str] = []
        totals: dict[str, str] = {}
        id_col = next((j for j, (f, _) in chosen.items() if f == "INVOICE_NUMBER"), None)
        for r, row in body:

            def text(j: int, r: int = r, row: list = row, cells: list = cells) -> str:
                return format_value(row[j], cells[r][j].number_format) if j < len(row) else ""

            first = next((v for v in row if v not in (None, "")), "")
            ident = text(id_col) if id_col is not None else ""
            if (isinstance(first, str) and header_words(first)[:1] in (["total"], ["totaux"], ["sous"])) or (
                id_col is not None and not ident
            ):
                totals = {f: text(j) for j, (f, _) in chosen.items() if text(j)}
                totals["_ligne"] = str(cells[r][0].row)
                continue
            key = ident or f"ligne-{r}"
            if key not in records:
                records[key] = Record(row=cells[r][0].row)
                order.append(key)
            rec = records[key]
            item: dict[str, Value] = {}
            for j, (fld, _) in chosen.items():
                t = text(j)
                if not t:
                    continue
                v = Value(
                    t,
                    normalize(fld, t) if fld not in ("ITEM_QTY",) else normalize("TOTAL", t),
                    f"{ws.title}!{cells[r][j].coordinate}",
                )
                if fld in ITEM_FIELDS:
                    item[fld] = v
                elif fld in ("SUBTOTAL", "TAX", "TOTAL"):
                    parts.setdefault(key, {}).setdefault(fld, []).append(v)
                else:
                    rec.fields.setdefault(fld, v)
            if item:
                rec.items.append(item)
            for j, title in enumerate(header):
                if j not in chosen and title not in (None, "") and text(j):
                    rec.others.setdefault(str(title), text(j))
        for key, flds in parts.items():
            for fld, vals in flds.items():
                nums = [x.value for x in vals]
                if len(vals) == 1 or len(set(nums)) == 1 or None in nums:
                    records[key].fields[fld] = vals[0]  # montant de la facture répété sur chaque ligne
                else:  # montant par ligne : la facture = la somme
                    total = sum(float(n) for n in nums)
                    records[key].fields[fld] = Value(
                        " + ".join(x.text for x in vals), f"{total:.2f}", " + ".join(x.cell for x in vals)
                    )
        recs = [records[k] for k in order]
        for rec in recs:
            check_record(rec)
        return Register(ws.title, cells[h][0].row, columns, recs, totals)
    return None


def _num(v: Value | None) -> float | None:
    try:
        return float(v.value) if v is not None and v.value is not None else None
    except ValueError:
        return None


def check_record(rec: Record) -> None:
    """Contrôles simples (début du Verifier) : HT + TVA = TTC, et Qté × PU ≤ HT pour une ligne."""
    ht, tva, ttc = (_num(rec.fields.get(f)) for f in ("SUBTOTAL", "TAX", "TOTAL"))
    if None not in (ht, tva, ttc):
        rec.checks.append("HT + TVA = TTC : " + ("ok" if abs(ht + tva - ttc) <= 0.02 else "ÉCART"))
    if len(rec.items) == 1 and ht is not None:
        it = rec.items[0]
        q, pu = _num(it.get("ITEM_QTY")), _num(it.get("ITEM_UNIT_PRICE"))
        if q is not None and pu is not None:
            # frais à part (« Frais_Transport_HT », « Port »…) : comptés dans le HT
            fees = 0.0
            for title, txt in rec.others.items():
                if {"frais", "port", "transport"} & set(header_words(title)):
                    amount = normalize("TOTAL", txt)
                    fees += float(amount) if amount else 0.0
            diff = ht - q * pu - fees
            rec.checks.append(
                "Qté × PU (+ frais) = HT : "
                + ("ok" if abs(diff) <= 0.02 else f"écart {diff:+.2f} (frais, remise ?)")
            )
