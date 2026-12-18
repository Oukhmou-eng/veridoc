import pytest

from veridoc.schema import Document, Page, Word, normalize_bbox, read_jsonl, write_jsonl


def test_normalize_bbox_scales_and_fixes_order():
    assert normalize_bbox(100, 50, 0, 0, 200, 100) == (0, 0, 500, 500)
    assert normalize_bbox(-5, 0, 250, 100, 200, 100) == (0, 0, 1000, 1000)


def test_word_rejects_bad_bbox():
    with pytest.raises(ValueError):
        Word(text="x", bbox=(10, 10, 5, 20))
    with pytest.raises(ValueError):
        Word(text="x", bbox=(0, 0, 1200, 10))


def test_jsonl_roundtrip(tmp_path):
    doc = Document(id="d1", source="test", split="train", pages=[
        Page(number=1, width=600, height=800,
             words=[Word("Total", (10, 900, 80, 920)), Word("12,50", (100, 900, 160, 920), "B-TOTAL")]),
    ])
    path = tmp_path / "d.jsonl"
    assert write_jsonl([doc], path) == 1
    [back] = list(read_jsonl(path))
    assert back == doc
