from decimal import Decimal

import pytest

pytest.importorskip("reportlab")

from veridoc.labels import LABEL2ID, spans  # noqa: E402
from veridoc.schema import Word  # noqa: E402
from veridoc.synth.align import Written, transfer  # noqa: E402
from veridoc.synth.invoice_pro import en_lettres, fmt_amount, generate_invoice  # noqa: E402


def test_en_lettres():
    assert en_lettres(20400) == "vingt mille quatre cents"
    assert en_lettres(71) == "soixante et onze"
    assert en_lettres(80) == "quatre-vingts"
    assert en_lettres(1_200_000) == "un million deux cent mille"
    assert en_lettres(1001) == "mille un"
    assert en_lettres(80000) == "quatre-vingt mille" or en_lettres(80000) == "quatre-vingts mille"


def test_fmt_amount():
    x = Decimal("1234.5")
    assert [fmt_amount(x, s) for s in range(5)] == ["1 234,50", "1234,50", "1.234,50", "1 234.50", "1,234.50"]


def test_transfer_follows_parser_order():
    # écrit : « Étude numérique » (désignation sur 2 lignes) puis « 3 » (qté) au milieu.
    written = [
        Written("Étude", (10, 100, 60, 110), "ITEM_DESC", 1),
        Written("numérique", (10, 115, 90, 125), "ITEM_DESC", 1),
        Written("3", (500, 100, 510, 110), "ITEM_QTY", 2),
    ]
    parsed = [
        Word("Étude", (10, 100, 60, 110)),
        Word("3", (500, 100, 510, 110)),
        Word("numérique", (10, 115, 90, 125)),
    ]
    words, misses = transfer(written, parsed)
    assert misses == 0
    assert [w.label for w in words] == ["B-ITEM_DESC", "B-ITEM_QTY", "B-ITEM_DESC"]


def test_generated_invoices_are_consistent(tmp_path):
    for seed in range(8):
        doc = generate_invoice(seed, tmp_path)
        labels = [w.label for w in doc.pages[0].words]
        assert all(lab in LABEL2ID for lab in labels)
        found = {name for name, _, _ in spans(labels)}
        for name in (
            "VENDOR_NAME",
            "CUSTOMER_NAME",
            "INVOICE_NUMBER",
            "DATE",
            "TOTAL",
            "SUBTOTAL",
            "TAX",
            "ITEM_DESC",
            "ITEM_PRICE",
        ):
            assert name in found, (seed, name)
        # le total étiqueté vaut bien HT + TVA
        values = {f.name: f.value for f in doc.fields}

        def num(s: str) -> Decimal:
            return Decimal("".join(ch for ch in s if ch.isdigit())) / 100

        assert num(values["SUBTOTAL"]) + num(values["TAX"]) == num(values["TOTAL"])
        assert doc.stats["profile"] in ("MA", "FR")
        assert doc.split in ("train", "test")


def test_every_family_generates_consistent_invoices(tmp_path):
    from collections import defaultdict

    seen = defaultdict(int)
    seed = 0
    while (
        min(seen.get(f, 0) for f in ("standard", "utility", "telecom", "ecommerce", "fees")) < 2
        and seed < 300
    ):
        doc = generate_invoice(seed, tmp_path)
        seed += 1
        fam = doc.stats["family"]
        seen[fam] += 1
        found = {name for name, _, _ in spans([w.label for w in doc.pages[0].words])}
        assert {"VENDOR_NAME", "CUSTOMER_NAME", "TOTAL", "ITEM_DESC", "ITEM_PRICE"} <= found, (seed, fam)
        values = {f.name: f.value for f in doc.fields}

        def num(s: str) -> Decimal:
            return Decimal("".join(ch for ch in s if ch.isdigit())) / 100

        assert num(values["SUBTOTAL"]) + num(values["TAX"]) == num(values["TOTAL"]), (seed, fam)
    assert len(seen) == 5


def test_exam_labels_file_is_valid():
    import json
    from pathlib import Path

    spec = json.loads((Path(__file__).parents[1] / "data" / "exam" / "plusFacteurs_labels.json").read_text())
    assert "3" not in spec["pages"]  # page en anglais exclue
    for info in spec["pages"].values():
        used = set()
        for s in info["spans"]:
            assert f"B-{s['field']}" in LABEL2ID
            rng = set(range(s["start"], s["end"] + 1))
            assert not used & rng
            used |= rng
            assert len(s["text"].split(" ")) == len(rng)


def test_exam_pages_are_dropped_from_training():
    from veridoc.extraction.data import drop_exam_pages, exam_fingerprints
    from veridoc.schema import Document, Page, Word

    fps = exam_fingerprints()
    assert len(fps) == 6
    exam_page = Page(number=1, width=600, height=800,
                     words=[Word(text=t, bbox=(0, 0, 1, 1)) for t in fps[0]])
    other = Page(number=2, width=600, height=800,
                 words=[Word(text=t, bbox=(0, 0, 1, 1)) for t in ["Facture", "N°", "12", "Total"]])
    docs = [Document(id="a", source="user", split="train", pages=[exam_page, other])]
    kept, removed = drop_exam_pages(docs)
    assert removed == 1 and len(kept) == 1 and kept[0].pages == [other]


def test_sentence_meta_and_untitled_vendor(tmp_path):
    """v17 : « Facture n° X, établie le 24 avril 2023 » et vendeur sans titre : étiquettes complètes."""
    from veridoc.extraction.normalize import normalize, normalize_date
    from veridoc.synth.invoice_pro import generate_invoice

    found = 0
    for seed in range(9, 13):
        ws = generate_invoice(seed, tmp_path).pages[0].words
        for i, w in enumerate(ws):
            if w.text in ("établie", "émise", "datée"):
                found += 1
                assert ws[i - 1].label == "B-INVOICE_NUMBER"
                assert ws[i + 2].label == "B-DATE"
    assert found
    assert normalize("INVOICE_NUMBER", "FA241203,") == "FA241203"
    assert normalize_date("24 avril 2023,") == "2023-04-24"
    assert normalize_date("le 3 mai 2024") == "2024-05-03"
