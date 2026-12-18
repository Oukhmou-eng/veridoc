import pytest

pytest.importorskip("reportlab")
pytest.importorskip("torch")

from veridoc.extraction.assemble import group_items, merge_multiline  # noqa: E402
from veridoc.extraction.infer import ExtractedField  # noqa: E402
from veridoc.labels import spans  # noqa: E402
from veridoc.synth.invoice_pro import generate_invoice  # noqa: E402


def _gold_fields(doc):
    words = doc.pages[0].words
    out = []
    for name, a, b in spans([w.label for w in words]):
        ws = words[a:b]
        box = (
            min(w.bbox[0] for w in ws),
            min(w.bbox[1] for w in ws),
            max(w.bbox[2] for w in ws),
            max(w.bbox[3] for w in ws),
        )
        out.append(ExtractedField(name, " ".join(w.text for w in ws), None, 1.0, 1, box, list(range(a, b))))
    return out


def test_multiline_pieces_are_merged_and_items_grouped(tmp_path):
    for seed in range(60):
        doc = generate_invoice(seed, tmp_path)
        fields = merge_multiline(_gold_fields(doc))
        assert sum(f.name == "VENDOR_ADDRESS" for f in fields) <= 3, seed  # en-tête, cadre, pied de page
        assert sum(f.name == "CUSTOMER_ADDRESS" for f in fields) == 1, seed
        items = group_items(fields)
        assert len(items) == doc.stats["items"], seed
        assert all(it["desc"] for it in items), seed
        if doc.stats["family"] == "standard":
            assert all(it["qty"] and it["unit_price"] for it in items), seed
