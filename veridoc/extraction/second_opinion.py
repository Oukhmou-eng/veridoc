"""Deuxième lecture des en-têtes ambigus. Les montants et articles restent ceux du modèle principal."""

from collections import Counter, defaultdict
from dataclasses import replace

from veridoc.extraction.normalize import normalize_date
from veridoc.extraction.resolve import PARTIES, _key

HEADER = {"VENDOR_NAME", "CUSTOMER_NAME", "INVOICE_NUMBER", "DATE", "DUE_DATE"}


def _group(fields):
    groups = defaultdict(list)
    for field in fields:
        if field.name in HEADER:
            groups[field.page, field.name].append(field)
    return groups


def _valid(field):
    return bool(field.value) and not (field.name == "INVOICE_NUMBER" and normalize_date(field.text))


def second_opinion(doc, primary, predict):
    """Le second modèle doit proposer une valeur unique, présente dans la page."""
    groups = _group(primary)
    uncertain = {
        key for key, fields in groups.items()
        if len({f.value for f in fields}) > 1 or not any(_valid(f) for f in fields)
    }
    for page in {key[0] for key in groups}:
        dates = groups.get((page, "DATE"), [])
        due = groups.get((page, "DUE_DATE"), [])
        if dates and due and dates[0].value and due[0].value and dates[0].value > due[0].value:
            uncertain.update([(page, "DATE"), (page, "DUE_DATE")])
    # Un seul conflit est souvent une référence secondaire dans une facture bien lue.
    counts = Counter(page for page, _ in uncertain)
    pages = set()
    for page in doc.pages:
        if counts[page.number] >= 2:
            roles = {PARTIES.get(_key(w.text)) for w in page.words if w.bbox[1] <= 430}
            if {"VENDOR_NAME", "CUSTOMER_NAME"} <= roles:
                pages.add(page.number)
    uncertain = {key for key in uncertain if key[0] in pages}
    if not uncertain:
        return primary
    other = _group(predict())
    replacements = {}
    for key in uncertain:
        options = [f for f in other[key] if _valid(f)]
        if len({f.value for f in options}) != 1:
            continue
        choice = max(options, key=lambda f: f.confidence)
        replacements[key] = replace(choice, review_reason="seconde lecture")
    # Écarter la page si les propositions occupent déjà les mots d'un autre champ retenu.
    for page in {key[0] for key in replacements}:
        selected = [f for f in primary if f.page == page and (page, f.name) not in replacements]
        used = {i for f in selected for i in f.word_ids}
        for key, choice in list(replacements.items()):
            if key[0] != page:
                continue
            if used.intersection(choice.word_ids):
                replacements = {k: f for k, f in replacements.items() if k[0] != page}
                break
            used.update(choice.word_ids)
    if not replacements:
        return primary
    kept = [f for f in primary if (f.page, f.name) not in replacements]
    return sorted(kept + list(replacements.values()), key=lambda f: (f.page, f.bbox[1], f.bbox[0]))
