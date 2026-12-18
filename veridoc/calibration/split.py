"""Partage déterministe d'un jeu en deux moitiés disjointes : fit (ajuste T) et eval (mesure l'ECE).

La calibration de la température doit se faire sur des données qui ne servent PAS à la mesurer :
sinon l'ECE « après » est optimiste par construction. On hache l'identifiant du document pour
répartir chaque source 50/50, de façon reproductible et sans tenir compte de l'ordre des fichiers.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

from veridoc.schema import Document


def bucket_of(doc_id: str) -> str:
    """« fit » ou « eval » selon le hachage SHA-256 de l'identifiant (stable d'une exécution à l'autre)."""
    digest = hashlib.sha256(doc_id.encode("utf-8")).digest()
    return "fit" if digest[0] % 2 == 0 else "eval"


def split_fit_eval(docs: Iterable[Document]) -> tuple[list[Document], list[Document]]:
    """Sépare les documents en deux listes disjointes (fit, eval), sans mélanger les rôles."""
    fit: list[Document] = []
    eval_: list[Document] = []
    for d in docs:
        (fit if bucket_of(d.id) == "fit" else eval_).append(d)
    return fit, eval_
