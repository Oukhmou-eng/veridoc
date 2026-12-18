import json
from pathlib import Path

from veridoc.datasets.xfund import convert_xfund

SAMPLE = Path(__file__).parent / "fixtures" / "xfund_fr_sample.json"


def test_real_xfund_french_document():
    raw = json.loads(SAMPLE.read_text(encoding="utf-8"))["documents"][0]
    doc = convert_xfund(raw, "validation")
    words = doc.pages[0].words
    assert len(words) > 50
    assert all(0 <= v <= 1000 for w in words for v in w.bbox)
    labels = {w.label.partition("-")[2] for w in words} - {""}
    assert labels <= {"HEADER", "KEY", "VALUE"} and "KEY" in labels
    for f in doc.fields:  # chaque champ commence par un B-
        assert words[f.word_ids[0]].label == f"B-{f.name}"
    assert any(ch in " ".join(w.text for w in words) for ch in "éèàç")
