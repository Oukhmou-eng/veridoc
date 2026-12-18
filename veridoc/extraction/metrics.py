"""Métriques au niveau des champs (pas des tokens) : c'est ce qui compte pour l'utilisateur.

Un champ prédit est correct seulement si son type ET ses mots exacts sont les bons
(même définition que seqeval en mode strict).
"""

from __future__ import annotations

from collections import Counter

from veridoc.labels import INVOICE_FIELDS, spans


def field_scores(gold: list[list[str]], pred: list[list[str]]) -> dict:
    """gold, pred : pour chaque page, la liste des étiquettes BIO de ses mots."""
    tp, n_gold, n_pred = Counter(), Counter(), Counter()
    for g, p in zip(gold, pred, strict=True):
        gs, ps = set(spans(g)), set(spans(p))
        for name, *_ in gs:
            n_gold[name] += 1
        for name, *_ in ps:
            n_pred[name] += 1
        for name, *_ in gs & ps:
            tp[name] += 1

    def prf(t, ng, np_):
        prec = t / np_ if np_ else 0.0
        rec = t / ng if ng else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        return {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4), "support": ng}

    per_field = {f: prf(tp[f], n_gold[f], n_pred[f]) for f in sorted(n_gold | n_pred)}
    micro = prf(sum(tp.values()), sum(n_gold.values()), sum(n_pred.values()))
    # F1 sur les seuls champs de facture (sans HEADER / KEY / VALUE des formulaires XFUND)
    inv = [f for f in per_field if f in INVOICE_FIELDS]
    invoice = prf(sum(tp[f] for f in inv), sum(n_gold[f] for f in inv), sum(n_pred[f] for f in inv))
    return {"micro": micro, "invoice": invoice, "per_field": per_field}
