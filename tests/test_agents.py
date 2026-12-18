from datetime import date, timedelta

import pytest

torch = pytest.importorskip("torch")

from veridoc.agents.reader import detect_kind  # noqa: E402
from veridoc.agents.verifier import verdict, verify  # noqa: E402
from veridoc.extraction.infer import ExtractedField  # noqa: E402
from veridoc.schema import Document, Page, Word  # noqa: E402


def _mk(name: str, value: str | None, confidence: float = 0.9) -> ExtractedField:
    return ExtractedField(
        name=name, text=str(value), value=value, confidence=confidence,
        page=1, bbox=(0, 0, 10, 10), word_ids=[0],
    )


def _good_efields() -> list[ExtractedField]:
    return [
        _mk("VENDOR_NAME", "ACME SARL"),
        _mk("INVOICE_NUMBER", "F-2026-001"),
        _mk("DATE", "2026-03-12"),
        _mk("SUBTOTAL", "100.00"),
        _mk("TAX", "20.00"),
        _mk("TOTAL", "120.00"),
        _mk("ITEM_PRICE", "100.00"),
    ]


def _good_fields() -> list[dict]:
    return [f.to_dict() for f in _good_efields()]


def _status(checks, rule_prefix: str) -> str:
    return next(c.status for c in checks if c.rule.startswith(rule_prefix))


def test_verifier_accepts_coherent_invoice():
    checks = verify(_good_fields(), today=date(2026, 3, 20))
    assert verdict(checks) == "accept"
    assert all(c.status == "ok" for c in checks)


def test_verifier_flags_bad_total():
    fields = _good_fields()
    fields[5] = _mk("TOTAL", "130.00").to_dict()
    checks = verify(fields, today=date(2026, 3, 20))
    assert _status(checks, "HT + TVA") == "fail"
    assert verdict(checks) == "review"


def test_verifier_flags_items_sum_mismatch():
    fields = _good_fields()
    fields[6] = _mk("ITEM_PRICE", "80.00").to_dict()
    checks = verify(fields, today=date(2026, 3, 20))
    assert _status(checks, "Somme des articles") == "fail"


def test_verifier_flags_future_date():
    fields = _good_fields()
    fields[2] = _mk("DATE", (date.today() + timedelta(days=30)).isoformat()).to_dict()
    checks = verify(fields)
    assert _status(checks, "DATE valide") == "fail"
    assert verdict(checks) == "review"


def test_verifier_accepts_future_due_date():
    fields = _good_fields()
    fields.append(_mk("DUE_DATE", (date.today() + timedelta(days=30)).isoformat()).to_dict())
    checks = verify(fields)
    assert _status(checks, "DUE_DATE valide") == "ok"
    assert verdict(checks) == "accept"


def test_verifier_flags_missing_required_field():
    fields = [f for f in _good_fields() if f["name"] != "VENDOR_NAME"]
    checks = verify(fields, today=date(2026, 3, 20))
    assert _status(checks, "champs obligatoires") == "fail"
    assert verdict(checks) == "review"


def test_verifier_flags_low_confidence():
    fields = _good_fields()
    fields[2]["confidence"] = 0.2
    checks = verify(fields, today=date(2026, 3, 20), confidence_threshold=0.5)
    assert _status(checks, "confiance") == "warn"


def test_verifier_flags_unparsable_date():
    fields = _good_fields()
    fields[2] = _mk("DATE", None).to_dict()
    checks = verify(fields, today=date(2026, 3, 20))
    assert _status(checks, "valeurs normalisables") == "warn"
    assert verdict(checks) == "review"  # valeur non normalisable -> revue humaine


def test_reader_detects_kinds():
    assert detect_kind("a.docx") == "docx"
    assert detect_kind("a.xlsx") == "xlsx"
    assert detect_kind("photo.jpg") == "image"
    assert detect_kind("a.pdf", Document(id="d", source="x", split="test")) == "pdf-digital"
    ocr_doc = Document(
        id="d", source="x", split="test",
        pages=[Page(1, 100, 100, [Word("TOTAL", (0, 0, 10, 10), confidence=0.8)])],
    )
    assert detect_kind("scan.pdf", ocr_doc) == "pdf-scan"


def _fake_doc() -> Document:
    words = [
        Word("ACME", (10, 10, 100, 30)), Word("TOTAL", (10, 900, 90, 920)),
        Word("120", (200, 900, 260, 920)),
    ]
    return Document(id="fake", source="user", split="test", pages=[Page(1, 600, 800, words)])


class _FakeExtractor:
    def __init__(self, fields):
        self.fields = fields

    def extract(self, doc):
        return self.fields


def test_graph_accepts_coherent_invoice(monkeypatch):
    from veridoc.agents import graph as g

    monkeypatch.setattr(g, "read", lambda path, via_pdf=False: ("docx", _fake_doc()))
    _graph, _config, state = g.run_file("facture.docx", extractor=_FakeExtractor(_good_efields()))
    assert "__interrupt__" not in state
    assert state["verdict"] == "accept"
    assert state["kind"] == "docx"
    assert state["fields"] and state["checks"]


def test_graph_interrupts_on_anomaly_then_resumes(monkeypatch):
    from veridoc.agents import graph as g

    monkeypatch.setattr(g, "read", lambda path, via_pdf=False: ("docx", _fake_doc()))
    fields = _good_efields()
    fields[4] = _mk("TAX", "25.00")  # HT + TVA != TTC
    graph, config, state = g.run_file("facture.docx", extractor=_FakeExtractor(fields))
    assert state["verdict"] == "review"
    assert "__interrupt__" in state

    final = g.resume(graph, config, {"decision": "corrigé", "TOTAL": "125.00"})
    assert final["validation"]["decision"] == "corrigé"
    assert final["verdict"] == "review"
