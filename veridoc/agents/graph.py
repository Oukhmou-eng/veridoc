"""Graphe d'agents (LangGraph) : Reader -> Extractor -> Verifier, puis décision.

- Verifier « ok » partout   -> accepté automatiquement (la suite : écriture PostgreSQL, phase 6) ;
- au moins un écart / doute -> le graphe s'interrompt (`interrupt`) et attend la validation humaine ;
  la reprise se fait avec `resume(graph, config, décision)`.

Rien n'écrit en base ici : le graphe prépare l'état et la décision, la persistance viendra de `veridoc/db`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from veridoc.agents.extractor import extract_fields
from veridoc.agents.reader import read
from veridoc.agents.state import InvoiceState
from veridoc.agents.verifier import verdict, verify
from veridoc.extraction.infer import Extractor
from veridoc.extraction.routing import model_label, second_model, select_model
from veridoc.schema import Document

DEFAULT_MODEL = "auto"


def build_graph(extractor=None, model: str | Path = DEFAULT_MODEL,
                confidence_threshold: float = 0.5, checkpointer: Any = None, via_pdf: bool = False):
    """Construit et compile le graphe.

    `extractor` : objet exposant `.extract(doc)` (tests, modèles alternatifs). Sinon `Extractor(model)`
    est chargé au premier passage — pas au montage du graphe."""
    loaded: dict[Path, Extractor] = {}

    def reader_node(state: InvoiceState) -> dict:
        kind, doc = read(state["path"], via_pdf=via_pdf)
        return {"kind": kind, "document": doc.to_dict()}

    def extractor_node(state: InvoiceState) -> dict:
        doc = Document.from_dict(state["document"])
        selected, label = extractor, "custom"
        secondary = None
        if selected is None:
            path = select_model(state["kind"], model, via_pdf=via_pdf)
            secondary = second_model(path, model)
            if path not in loaded:
                loaded[path] = Extractor(path)
            selected, label = loaded[path], model_label(path)
        fields = extract_fields(selected, doc, secondary)
        return {"model": label, "fields": [f.to_dict() for f in fields]}

    def verifier_node(state: InvoiceState) -> dict:
        checks = verify(state.get("fields", []), confidence_threshold=confidence_threshold)
        return {"checks": [c.to_dict() for c in checks], "verdict": verdict(checks)}

    def human_review_node(state: InvoiceState) -> dict:
        answer = interrupt({
            "verdict": state.get("verdict"),
            "checks": state.get("checks"),
            "fields": state.get("fields"),
        })
        return {"validation": answer if isinstance(answer, dict) else {"decision": answer}}

    graph = StateGraph(InvoiceState)
    graph.add_node("reader", reader_node)
    graph.add_node("extractor", extractor_node)
    graph.add_node("verifier", verifier_node)
    graph.add_node("human_review", human_review_node)
    graph.add_edge(START, "reader")
    graph.add_edge("reader", "extractor")
    graph.add_edge("extractor", "verifier")
    graph.add_conditional_edges(
        "verifier",
        lambda s: "accept" if s.get("verdict") == "accept" else "review",
        {"accept": END, "review": "human_review"},
    )
    graph.add_edge("human_review", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


def config_for(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def run_file(path: str | Path, thread_id: str | None = None, **kwargs) -> tuple[Any, dict, dict]:
    """Lance le pipeline sur un fichier. Renvoie (graphe, config, état).

    Si l'état contient « __interrupt__ », le graphe attend la décision humaine :
        graph.invoke(Command(resume={...}), config)   # ou resume(graph, config, decision)
    """
    graph = build_graph(**kwargs)
    config = config_for(thread_id or Path(path).stem)
    state = graph.invoke({"path": str(path)}, config=config)
    return graph, config, state


def resume(graph, config: dict, decision: dict) -> dict:
    """Reprend un graphe interrompu avec la décision du relecteur humain."""
    return graph.invoke(Command(resume=decision), config=config)
