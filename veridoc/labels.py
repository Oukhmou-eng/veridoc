"""Schéma d'étiquettes unique de VeriDoc et correspondances depuis les jeux publics.

Chaque mot reçoit une étiquette BIO : B-X pour le premier mot d'un champ X,
I-X pour les suivants, O pour tout le reste.
"""

from __future__ import annotations

# Champs de facture (le cœur du projet)
INVOICE_FIELDS = [
    "VENDOR_NAME",
    "VENDOR_ADDRESS",
    "CUSTOMER_NAME",
    "CUSTOMER_ADDRESS",
    "INVOICE_NUMBER",
    "DATE",
    "DUE_DATE",
    "SUBTOTAL",
    "TAX",
    "TOTAL",
    "CURRENCY",
    "ITEM_DESC",
    "ITEM_QTY",
    "ITEM_UNIT_PRICE",
    "ITEM_PRICE",
]

# Champs génériques clé/valeur : utilisés seulement pour FUNSD (formulaires)
GENERIC_FIELDS = ["HEADER", "KEY", "VALUE"]

FIELDS = INVOICE_FIELDS + GENERIC_FIELDS

LABELS = ["O"] + [f"{p}-{f}" for f in FIELDS for p in ("B", "I")]
LABEL2ID = {label: i for i, label in enumerate(LABELS)}
ID2LABEL = dict(enumerate(LABELS))

# --- correspondances : étiquette d'origine (sans préfixe B-/I-) -> champ VeriDoc ---

SROIE_MAP = {
    "COMPANY": "VENDOR_NAME",
    "ADDRESS": "VENDOR_ADDRESS",
    "DATE": "DATE",
    "TOTAL": "TOTAL",
}

FUNSD_MAP = {
    "HEADER": "HEADER",
    "QUESTION": "KEY",
    "ANSWER": "VALUE",
}

# CORD : catégories de lignes. Ce qui n'est pas listé devient "O".
CORD_MAP = {
    "menu.nm": "ITEM_DESC",
    "menu.cnt": "ITEM_QTY",
    "menu.unitprice": "ITEM_UNIT_PRICE",
    "menu.price": "ITEM_PRICE",
    "sub_total.subtotal_price": "SUBTOTAL",
    "sub_total.tax_price": "TAX",
    "total.total_price": "TOTAL",
}


def map_bio(tag: str, mapping: dict[str, str]) -> str:
    """Convertit une étiquette BIO d'origine ("B-COMPANY") vers VeriDoc ("B-VENDOR_NAME")."""
    if tag == "O" or "-" not in tag:
        return "O"
    prefix, name = tag.split("-", 1)
    target = mapping.get(name.upper())
    if target is None or prefix not in ("B", "I"):
        return "O"
    return f"{prefix}-{target}"


def spans(labels: list[str]) -> list[tuple[str, int, int]]:
    """Regroupe une suite BIO en champs : liste de (champ, début, fin exclusive).

    Un I-X sans B-X avant lui ouvre quand même un champ (tolérant aux erreurs du modèle).
    """
    out: list[tuple[str, int, int]] = []
    current: str | None = None
    start = 0
    for i, tag in enumerate([*labels, "O"]):
        prefix, _, name = tag.partition("-")
        continues = prefix == "I" and name == current
        if current is not None and not continues:
            out.append((current, start, i))
            current = None
        if prefix in ("B", "I") and not continues:
            current, start = name, i
    return out
