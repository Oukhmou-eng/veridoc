"""Résolution des champs de facture à partir des libellés et des positions sur chaque page."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import replace

from veridoc.extraction.infer import ExtractedField
from veridoc.extraction.normalize import normalize, normalize_date
from veridoc.labels import INVOICE_FIELDS

UNIQUE = {name for name in INVOICE_FIELDS if not name.startswith("ITEM_")}
PARTIES = {"vendeur": "VENDOR_NAME", "fournisseur": "VENDOR_NAME",
           "acheteur": "CUSTOMER_NAME", "client": "CUSTOMER_NAME"}
TITLES = {"facture", "avoir"}
TOTAL_LABELS = {"SUBTOTAL": r"total (ht|net)", "TOTAL": r"total ttc", "TAX": r"(?:total )?tva"}


def _key(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c)).strip(" :")


def _line(a, b):
    overlap = min(a[3], b[3]) - max(a[1], b[1])
    return overlap > 0.5 * min(a[3] - a[1], b[3] - b[1])


def _prefix(words, box):
    left = sorted((w for w in words if w.bbox[2] <= box[0] and _line(w.bbox, box)),
                  key=lambda w: w.bbox[0])
    return _key(" ".join(w.text for w in left[-5:]))


def _following(words, anchor):
    """Première suite de mots à droite ou sous un titre, sans franchir une colonne."""
    x, _, right, bottom = anchor.bbox
    inline = sorted((i for i, w in enumerate(words)
                     if right <= w.bbox[0] and _line(anchor.bbox, w.bbox)), key=lambda i: words[i].bbox[0])
    if inline and words[inline[0]].bbox[0] - right <= 35:
        row = inline
    else:
        below = [i for i, w in enumerate(words)
                 if bottom <= w.bbox[1] <= bottom + 28 and abs(w.bbox[0] - x) <= 35]
        if not below:
            return []
        first = min(below, key=lambda i: words[i].bbox[1])
        start = words[first].bbox
        row = sorted((i for i, w in enumerate(words) if w.bbox[0] >= start[0] and _line(start, w.bbox)),
                     key=lambda i: words[i].bbox[0])
    ids = []
    for i in row:
        if ids and words[i].bbox[0] - words[ids[-1]].bbox[2] > 50:
            break
        if words[i].text != ":":
            ids.append(i)
    return ids


def _anchors(words):
    for i, w in enumerate(words):
        key = _key(w.text)
        if normalize_date(w.text):
            prefix = _prefix(words, w.bbox)
            if re.search(r"\b(echeance|due date)$", prefix):
                yield "DUE_DATE", [i]
            elif re.search(r"\b(date d'emission|date de facture|date de facturation|invoice date)$", prefix):
                yield "DATE", [i]
        if w.bbox[1] > 430 or (key not in PARTIES and key not in TITLES):
            continue
        # « Code client », « référence facture » et « fournisseur de ... » ne sont pas des titres.
        if any(0 <= w.bbox[0] - prev.bbox[2] < 45 and _line(prev.bbox, w.bbox)
               for prev in words if prev is not w):
            continue
        ids = _following(words, w)
        if not ids:
            continue
        if key in PARTIES:
            text = " ".join(words[j].text for j in ids)
            first = _key(words[ids[0]].text)
            if (not text or len(ids) > 10 or not text[0].isalpha() or re.search(r"[:@—]|\d", text)
                    or first in PARTIES or first in TITLES
                    or first in {"n°", "numero", "adresse", "code", "date", "de", "votre", "d'echeance"}):
                continue
            yield PARTIES[key], ids
        elif w.bbox[1] < 230:
            j = ids[0]
            if _key(words[j].text) in {"n°", "no", "numero", "nº"} and len(ids) > 1:
                j = ids[1]
            ref = words[j].text
            if (re.fullmatch(r"[\w/-]*\d[\w/-]*", ref) and len(ref) >= 4 and not normalize_date(ref)
                    and not ref.isdigit()):
                yield "INVOICE_NUMBER", [j]


def _from_words(page, name, ids):
    words = [page.words[i] for i in ids]
    text = " ".join(w.text for w in words)
    box = (min(w.bbox[0] for w in words), min(w.bbox[1] for w in words),
           max(w.bbox[2] for w in words), max(w.bbox[3] for w in words))
    # Aucune probabilité du classifieur pour cette nouvelle attribution.
    return ExtractedField(name, text, normalize(name, text), 0.0, page.number, box, ids,
                          sorted({w.cell for w in words if w.cell}) or None, review_reason="libellé")


def _resolve_page(page, fields):
    groups = defaultdict(list)
    anchors = defaultdict(list)
    for field in fields:
        if field.name in UNIQUE:
            groups[field.name].append(field)
        else:
            yield field
    for name, ids in _anchors(page.words):
        anchors[name].append(ids)

    # Une seule colonne reconnue ne suffit pas pour réattribuer les deux parties.
    if not all(len(anchors[key]) == 1 for key in PARTIES.values()):
        for key in PARTIES.values():
            anchors.pop(key, None)

    for name in groups.keys() | anchors.keys():
        candidates = groups[name]
        if not candidates and not anchors[name]:
            continue
        if len(anchors[name]) == 1:
            ids = anchors[name][0]
            match = next((f for f in candidates if f.word_ids == ids), None)
            chosen = match or _from_words(page, name, ids)
        else:
            if name == "INVOICE_NUMBER":
                candidates = [f for f in candidates if not normalize_date(f.text)]
            if name in {"DATE", "DUE_DATE"}:
                candidates = [f for f in candidates if not re.search(
                    r"\b(livre le|livraison|commande|prestation|facture d'origine)$",
                    _prefix(page.words, f.bbox))]
                other = "DATE" if name == "DUE_DATE" else "DUE_DATE"
                candidates = [f for f in candidates if f.word_ids not in anchors[other]]
            if not candidates:
                continue

            def rank(field):
                label = TOTAL_LABELS.get(field.name)
                explicit = bool(label and re.search(rf"\b{label}$", _prefix(page.words, field.bbox)))
                return field.value is not None, explicit, field.confidence

            chosen = max(candidates, key=rank)
        if not chosen.review_reason and any(f.value != chosen.value for f in candidates):
            chosen = replace(chosen, review_reason="valeurs concurrentes")
        yield chosen


def resolve_fields(doc, fields):
    """Une valeur par champ simple et par page ; toutes les lignes d'articles sont conservées."""
    by_page = defaultdict(list)
    for field in fields:
        by_page[field.page].append(field)
    result = []
    for page in doc.pages:
        result.extend(_resolve_page(page, by_page.pop(page.number, [])))
    result.extend(f for group in by_page.values() for f in group)
    return sorted(result, key=lambda f: (f.page, f.bbox[1], f.bbox[0], f.name))
