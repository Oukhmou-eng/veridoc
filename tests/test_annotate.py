import json

import pytest

from veridoc.annotate.store import Store, default_split
from veridoc.schema import Document, Page, Word, read_jsonl


def _doc():
    words = [
        Word("Facture", (10, 10, 80, 20)),
        Word("F-12", (90, 10, 130, 20)),
        Word("Total", (10, 900, 60, 910)),
        Word("120,00", (500, 900, 560, 910)),
    ]
    return Document(id="x", source="user", split="inference", pages=[Page(1, 595, 842, words)])


def test_store_roundtrip_and_export(tmp_path):
    st = Store(tmp_path)
    st.save_new("fac1", _doc(), ["fac1_p1.png"])
    assert st.exists("fac1") and st.list()[0]["done"] is False
    st.update("fac1", [["O", "B-INVOICE_NUMBER", "O", "B-TOTAL"]], "train", done=False)
    assert not st.export_path.exists() or not st.export_path.read_text().strip()  # pas fait = pas exporté
    st.update("fac1", [["O", "B-INVOICE_NUMBER", "O", "B-TOTAL"]], "test", done=True)
    docs = list(read_jsonl(st.export_path))
    assert len(docs) == 1 and docs[0].split == "test" and docs[0].source == "real-fr"
    assert {f.name: f.value for f in docs[0].fields} == {"INVOICE_NUMBER": "F-12", "TOTAL": "120,00"}
    assert json.loads(st.path("fac1").read_text())["pages"][0]["image"] == "fac1_p1.png"


def test_store_rejects_bad_labels(tmp_path):
    st = Store(tmp_path)
    st.save_new("fac1", _doc(), [])
    with pytest.raises(ValueError):
        st.update("fac1", [["O", "B-NIMPORTE", "O", "O"]], "train", True)
    with pytest.raises(ValueError):
        st.update("fac1", [["O"]], "train", True)


def test_default_split_is_stable():
    assert default_split("abc") == default_split("abc")
    shares = sum(default_split(f"doc{i}") == "test" for i in range(1000)) / 1000
    assert 0.12 < shares < 0.28
