"""Jeu « facturesocr » (envoyé par Marouane) : une image de facture + les valeurs attendues en JSON, sans
position des mots. Ici :

- `gt_to_fields` : les valeurs attendues au format de nos champs (numéro, date, vendeur, client, articles,
  totaux), valeurs normalisées comme `normalize.py` ;
- `label_words` : retrouve chaque valeur dans les mots lus par notre OCR et pose les étiquettes BIO
  (étiquettes « faibles », faites automatiquement) ; renvoie aussi les champs non retrouvés. Une facture
  dont un champ n'est pas retrouvé n'est pas gardée pour l'entraînement (sinon le modèle apprendrait « O »
  sur un vrai champ).

Conventions de VeriDoc gardées : CURRENCY seulement à côté du total TTC ; nom du vendeur en pied de page = O
(on prend sa première apparition en haut) ; montant sans le symbole €.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from veridoc.extraction.normalize import normalize_amount, normalize_date


def load(path: str | Path) -> dict:
    d = json.loads(Path(path).read_text())
    gt = d["ground_truth"]
    d["gt"] = json.loads(gt) if isinstance(gt, str) else gt
    return d


def _amount(v) -> str:
    return f"{float(v):.2f}"


def gt_to_fields(gt: dict) -> dict:
    """Valeurs attendues, normalisées : {champ: valeur} + items [{desc, qty, unit_price, price}]."""
    return {
        "INVOICE_NUMBER": str(gt["invoice_number"]),
        "DATE": str(gt["date"]),
        "VENDOR_NAME": gt["seller"]["name"],
        "VENDOR_ADDRESS": gt["seller"]["address"],
        "CUSTOMER_NAME": gt["client"]["name"],
        "CUSTOMER_ADDRESS": gt["client"]["address"],
        "SUBTOTAL": _amount(gt["total_ht"]),
        "TAX": _amount(gt["vat_amount"]),
        "TOTAL": _amount(gt["total_ttc"]),
        "items": [
            {
                "desc": it["description"],
                "qty": str(it["quantity"]),
                "unit_price": _amount(it["unit_price"]),
                "price": _amount(it["amount"]),
            }
            for it in gt["items"]
        ],
    }


# ----------------------------------------------------------------------------------------- recherche


def norm_token(t: str) -> str:
    t = unicodedata.normalize("NFC", t).lower().strip(",.;:()[]|«»\"'")
    for p in ("n°", "no.", "#"):
        if t.startswith(p) and len(t) > len(p):
            t = t[len(p) :]
    return t


def norm_text(s: str) -> list[str]:
    return [x for x in (norm_token(t) for t in s.split()) if x]


def tok_match(a: str, b: str) -> bool:
    """Même mot, à une petite faute d'OCR près (« Guilbert » / « Guibert ») ; les nombres : exactement."""
    if a == b:
        return True
    if any(ch.isdigit() for ch in a + b) or min(len(a), len(b)) < 4:
        return False
    from veridoc.ocr.train_rec import edit_distance

    return edit_distance(a, b) <= max(1, len(b) // 6)


def _cy(b) -> float:
    return (b[1] + b[3]) / 2


def _h(b) -> float:
    return max(b[3] - b[1], 1)


def find_text(words, target: str, used: set, start: int = 0, max_skip: int = 8):
    """Indices des mots qui forment `target` (dans l'ordre de lecture, en sautant au plus `max_skip` mots
    entre deux morceaux : l'autre colonne lue sur la même ligne). Le plus court, puis le plus haut."""
    toks = norm_text(target)
    if not toks:
        return None
    norms = [norm_token(w[0]) for w in words]
    best = None
    for i in range(start, len(words)):
        if i in used or not tok_match(norms[i], toks[0]):
            continue
        idx, j, ok = [i], i, True
        for t in toks[1:]:
            k, skipped = j + 1, 0
            while k < len(words) and (not tok_match(norms[k], t) or k in used):
                k += 1
                skipped += 1
                if skipped > max_skip:
                    break
            if k >= len(words) or skipped > max_skip:
                ok = False
                break
            # pas plus de 3 lignes plus bas que le morceau d'avant
            if _cy(words[k][1]) - _cy(words[j][1]) > 3.5 * _h(words[j][1]):
                ok = False
                break
            idx.append(k)
            j = k
        if ok:
            key = (idx[-1] - idx[0], _cy(words[i][1]))
            if best is None or key < best[0]:
                best = (key, idx)
    return best[1] if best else None


def amount_spans(words, used: set, max_len: int = 3):
    """Tous les morceaux (1 à 3 mots de la même ligne) qui se lisent comme un montant -> (valeur, indices)."""
    out = []
    for i in range(len(words)):
        for n in range(1, max_len + 1):
            idx = list(range(i, min(i + n, len(words))))
            if len(idx) < n or any(k in used for k in idx):
                break
            if any(abs(_cy(words[k][1]) - _cy(words[i][1])) > 0.5 * _h(words[i][1]) for k in idx):
                break
            text = " ".join(words[k][0] for k in idx).replace("€", "").strip()
            if not re.fullmatch(r"-?[\d  .,]+", text) or not re.search(r"\d", text):
                continue
            # « 1 234,56 » : les morceaux après le premier font 3 chiffres (+ décimales)
            if n > 1 and not all(re.fullmatch(r"\d{3}([.,]\d{1,2})?€?", words[k][0]) for k in idx[1:]):
                continue
            v = normalize_amount(text)
            if v is not None:
                out.append((v, idx))
    return out


def label_words(words, gt: dict) -> tuple[list[str], list[str]]:
    """words : [(texte, bbox 0–1000)] dans l'ordre de lecture. -> (étiquettes BIO, champs non retrouvés)."""
    f = gt_to_fields(gt)
    labels = ["O"] * len(words)
    used: set[int] = set()
    missing: list[str] = []

    def put(field: str, idx) -> None:
        for n, k in enumerate(sorted(idx)):
            labels[k] = ("B-" if n == 0 else "I-") + field
            used.add(k)

    # 1. numéro (un mot) et date (1 à 3 mots)
    num = norm_token(f["INVOICE_NUMBER"])
    cand = [i for i, w in enumerate(words) if norm_token(w[0]) == num]
    if cand:
        put("INVOICE_NUMBER", [cand[0]])
    else:
        missing.append("INVOICE_NUMBER")
    found = None
    for i in range(len(words)):
        for n in (3, 1, 2):
            idx = list(range(i, min(i + n, len(words))))
            if (
                len(idx) == n
                and not used & set(idx)
                and all(any(c.isalnum() for c in words[k][0]) for k in idx)
            ):
                txt = " ".join(words[k][0] for k in idx).strip(",.;:()")
                if normalize_date(txt) == f["DATE"]:
                    found = idx
                    break
        if found:
            break
    put("DATE", found) if found else missing.append("DATE")

    # 2. articles : désignation, puis sur sa première ligne quantité / prix unitaire / montant
    pos = 0
    for n_it, it in enumerate(f["items"]):
        d = find_text(words, it["desc"], used, start=pos)
        if d is None:
            missing.append(f"ITEM_DESC#{n_it}")
            continue
        put("ITEM_DESC", d)
        pos = d[0] + 1
        line = [
            k
            for k in range(len(words))
            if abs(_cy(words[k][1]) - _cy(words[d[0]][1])) < 0.6 * _h(words[d[0]][1])
        ]
        spans = [(v, idx) for v, idx in amount_spans(words, used) if idx[0] in line]
        spans.sort(key=lambda s: words[s[1][0]][1][0])  # de gauche à droite
        price = [s for s in spans if s[0] == it["price"]]
        if price:
            put("ITEM_PRICE", price[-1][1])  # le montant est la colonne la plus à droite
        else:
            missing.append(f"ITEM_PRICE#{n_it}")
        spans = [s for s in spans if not used & set(s[1])]
        unit = [s for s in spans if s[0] == it["unit_price"]]
        if unit:
            put("ITEM_UNIT_PRICE", unit[-1][1])
        else:
            missing.append(f"ITEM_UNIT_PRICE#{n_it}")
        qty = [k for k in line if k not in used and norm_token(words[k][0]) in (it["qty"], it["qty"] + ",00")]
        if qty:
            put("ITEM_QTY", [qty[0]])
        else:
            missing.append(f"ITEM_QTY#{n_it}")

    # 3. totaux : la dernière apparition (le bas de la facture) ; le TTC d'abord
    for field in ("TOTAL", "TAX", "SUBTOTAL"):
        spans = [s for s in amount_spans(words, used) if s[0] == f[field]]
        if not spans:
            missing.append(field)
            continue
        idx = max(spans, key=lambda s: (_cy(words[s[1][0]][1]), words[s[1][0]][1][0]))[1]
        put(field, idx)
        if field == "TOTAL":
            k = max(idx) + 1
            if k < len(words) and words[k][0] in ("€", "EUR") and k not in used:
                put("CURRENCY", [k])

    # 4. noms puis adresses (première apparition en haut : le pied de page reste O)
    for field in ("VENDOR_NAME", "CUSTOMER_NAME", "VENDOR_ADDRESS", "CUSTOMER_ADDRESS"):
        idx = find_text(words, f[field], used)
        put(field, idx) if idx else missing.append(field)
    return labels, missing
