"""État partagé du graphe d'agents (LangGraph) : un état = une facture qui traverse le pipeline."""

from __future__ import annotations

from typing import TypedDict


class InvoiceState(TypedDict, total=False):
    path: str                  # fichier d'entrée
    model: str                 # modèle effectivement utilisé
    kind: str                  # pdf-digital | pdf-scan | docx | xlsx | image
    document: dict             # Document.to_dict() (format commun)
    fields: list[dict]         # ExtractedField.to_dict(), recollés (merge_multiline)
    checks: list[dict]         # contrôles déterministes du Verifier
    verdict: str               # "accept" (-> PostgreSQL) | "review" (-> validation humaine)
    validation: dict | None    # réponse humaine (après interrupt)
