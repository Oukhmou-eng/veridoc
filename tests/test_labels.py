from veridoc.labels import LABEL2ID, LABELS, SROIE_MAP, map_bio, spans


def test_label_ids_are_consistent():
    assert LABELS[0] == "O"
    assert all(LABELS[i] == lab for lab, i in LABEL2ID.items())
    assert "B-TOTAL" in LABEL2ID and "I-VENDOR_NAME" in LABEL2ID


def test_map_bio():
    assert map_bio("B-COMPANY", SROIE_MAP) == "B-VENDOR_NAME"
    assert map_bio("I-total", SROIE_MAP) == "I-TOTAL"
    assert map_bio("B-UNKNOWN", SROIE_MAP) == "O"
    assert map_bio("O", SROIE_MAP) == "O"


def test_spans():
    tags = ["O", "B-DATE", "I-DATE", "O", "B-TOTAL", "B-TOTAL", "I-TAX", "I-TAX"]
    assert spans(tags) == [("DATE", 1, 3), ("TOTAL", 4, 5), ("TOTAL", 5, 6), ("TAX", 6, 8)]
