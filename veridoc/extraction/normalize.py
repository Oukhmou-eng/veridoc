"""Normalisation des valeurs extraites : du texte de la facture vers une valeur exploitable.

« 1 234,56 » -> "1234.56" ; « 12 mars 2026 », « 12/03/2026 », « 2026-03-12 » -> "2026-03-12".
Si la normalisation échoue, on renvoie None : c'est un signal pour le Verifier (phase 5).
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

MOIS = {m: i for i, m in enumerate(
    ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
     "novembre", "décembre"], start=1)}
MOIS.update({"fevrier": 2, "aout": 8, "decembre": 12})

AMOUNT_FIELDS = {"SUBTOTAL", "TAX", "TOTAL", "ITEM_PRICE", "ITEM_UNIT_PRICE"}
DATE_FIELDS = {"DATE", "DUE_DATE"}


def normalize_amount(text: str) -> str | None:
    t = re.sub(r"[€$£]|EUR|MAD|DH", "", text, flags=re.I).replace(" ", " ").strip()
    t = t.replace(" ", "")
    if "," in t and "." in t:  # 1.234,56 (français) ou 1,234.56 (anglais) : le dernier est le décimal
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    elif t.count(".") > 1:  # 1.234.567 : séparateurs de milliers
        t = t.replace(".", "")
    try:
        return str(Decimal(t).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError):
        return None


def normalize_date(text: str) -> str | None:
    # « 24 avril 2023, » ou « le 24 avril 2023 » : l'OCR et les phrases gardent la ponctuation et l'article
    t = re.sub(r"^(?:le|du|au)\s+", "", text.strip().lower().strip(" ,.;:()"))
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
            y, mo, d = map(int, m.groups())
        elif m := re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})", t):
            d, mo, y = map(int, m.groups())
            y += 2000 if y < 100 else 0
        elif m := re.fullmatch(r"(\d{1,2})(?:er)?\s+([a-zéû]+)\s+(\d{4})", t):
            d, mo, y = int(m.group(1)), MOIS.get(m.group(2)), int(m.group(3))
            if mo is None:
                return None
        else:
            return None
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def normalize(field: str, text: str) -> str | None:
    if field in AMOUNT_FIELDS:
        return normalize_amount(text)
    if field in DATE_FIELDS:
        return normalize_date(text)
    if field == "ITEM_QTY":
        v = normalize_amount(text)
        return v.removesuffix(".00") if v else None
    # « F2024-0042, établie le… » : la virgule de la phrase reste collée au dernier mot
    return " ".join(text.split()).rstrip(",;:").rstrip() or None
