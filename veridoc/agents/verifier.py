"""Verifier : contrôles déterministes (Python pur, aucun modèle) sur les champs extraits.

Chaque contrôle a une règle lisible et un statut : "ok", "warn" (à regarder) ou "fail" (faux).
Une facture n'est acceptée que si TOUS les contrôles sont "ok" ; sinon elle part en revue humaine.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

TOLERANCE = 0.02
REQUIRED_FIELDS = ("VENDOR_NAME", "DATE", "TOTAL")
DATE_FIELDS = ("DATE", "DUE_DATE")
AMOUNT_FIELDS = {"SUBTOTAL", "TAX", "TOTAL", "ITEM_PRICE", "ITEM_UNIT_PRICE", "ITEM_QTY"}


@dataclass
class Check:
    rule: str
    status: str  # "ok" | "warn" | "fail"
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _first(fields: list[dict], name: str) -> dict | None:
    return next((f for f in fields if f.get("name") == name), None)


def _amount(fields: list[dict], name: str) -> float | None:
    f = _first(fields, name)
    if f is None or f.get("value") is None:
        return None
    try:
        return float(f["value"])
    except (TypeError, ValueError):
        return None


def verify(fields: list[dict], confidence_threshold: float = 0.5, today: date | None = None) -> list[Check]:
    """Applique toutes les règles et renvoie la liste des contrôles."""
    today = today or date.today()
    checks: list[Check] = []
    flagged = [f["name"] for f in fields if f.get("review_reason")]
    if flagged:
        checks.append(Check("arbitrage", "warn", "Champs à confirmer : " + ", ".join(sorted(set(flagged)))))

    # 1. Champs obligatoires présents
    missing = [n for n in REQUIRED_FIELDS if _first(fields, n) is None]
    checks.append(Check("champs obligatoires", "ok" if not missing else "fail",
                        "tous présents" if not missing else "manquants : " + ", ".join(missing)))

    # 2. Chaque valeur a pu être normalisée
    bad = list(dict.fromkeys(f.get("name", "?") for f in fields if f.get("value") is None))
    checks.append(Check("valeurs normalisables", "ok" if not bad else "warn",
                        "toutes normalisées" if not bad else "non normalisées : " + ", ".join(bad)))

    # 3. Confiance calibrée au-dessus du seuil
    low = [f for f in fields if float(f.get("confidence") or 0.0) < confidence_threshold]
    checks.append(Check(
        f"confiance >= {confidence_threshold:.2f}", "ok" if not low else "warn",
        "toutes au-dessus" if not low else
        f"{len(low)} champ(s) douteux : " + ", ".join(sorted({f.get("name", "?") for f in low})),
    ))

    # 4. HT + TVA = TTC
    ht, tva, ttc = _amount(fields, "SUBTOTAL"), _amount(fields, "TAX"), _amount(fields, "TOTAL")
    if None not in (ht, tva, ttc):
        diff = ht + tva - ttc
        ok = abs(diff) <= TOLERANCE
        checks.append(Check("HT + TVA = TTC", "ok" if ok else "fail",
                            "ok" if ok else f"écart {diff:+.2f}"))
    else:
        checks.append(Check("HT + TVA = TTC", "warn", "montants manquants : non vérifiable"))

    # 5. Somme des lignes d'articles = HT (si des articles et un HT existent)
    items = [float(f["value"]) for f in fields
             if f.get("name") == "ITEM_PRICE" and f.get("value") is not None]
    if items and ht is not None:
        diff = sum(items) - ht
        ok = abs(diff) <= TOLERANCE
        detail = f"{len(items)} article(s)" + ("" if ok else f", écart {diff:+.2f}")
        checks.append(Check("Somme des articles = HT", "ok" if ok else "fail", detail))

    # 6. Dates : lisibles et pas dans le futur
    inv_date: date | None = None
    for f in fields:
        if f.get("name") not in DATE_FIELDS or f.get("value") is None:
            continue
        try:
            d = date.fromisoformat(str(f["value"]))
        except ValueError:
            checks.append(Check(f"{f['name']} valide", "fail", f"date illisible : {f['value']}"))
            continue
        if d > today and f["name"] == "DATE":  # une échéance future est normale ; une date d'émission non
            checks.append(Check(f"{f['name']} valide", "fail", f"{d} est dans le futur"))
        else:
            checks.append(Check(f"{f['name']} valide", "ok", str(d)))
        if f["name"] == "DATE":
            inv_date = d

    # 7. Échéance cohérente avec la date de facture
    due_f = _first(fields, "DUE_DATE")
    if inv_date is not None and due_f is not None and due_f.get("value") is not None:
        try:
            due = date.fromisoformat(str(due_f["value"]))
        except ValueError:
            due = None
        if due is not None and due < inv_date:
            checks.append(Check("Échéance après date", "fail", f"{due} < {inv_date}"))

    # 8. Montants négatifs suspects
    neg = [f.get("name", "?") for f in fields
           if f.get("name") in AMOUNT_FIELDS and f.get("value") is not None and float(f["value"]) < 0]
    checks.append(Check("montants positifs", "ok" if not neg else "warn",
                        "ok" if not neg else "négatifs : " + ", ".join(sorted(set(neg)))))

    return checks


def verdict(checks: list[Check]) -> str:
    """« accept » si tous les contrôles sont ok, sinon « review » (validation humaine)."""
    return "accept" if all(c.status == "ok" for c in checks) else "review"
