from docx import Document as new_docx
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.shared import Cm

from veridoc.parsers.docx import parse_docx


def test_tabs_tables_footer(tmp_path):
    d = new_docx()
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "ACME SARL"
    t.rows[0].cells[1].text = "FACTURE"
    t.rows[0].cells[1].paragraphs[0].alignment = 2
    p = d.add_paragraph()
    p.paragraph_format.tab_stops.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT)
    p.add_run("Total HT")
    p.add_run().add_tab()
    p.add_run("1 234,00")
    d.sections[0].footer.is_linked_to_previous = False
    d.sections[0].footer.paragraphs[0].text = "ICE 0012"
    d.save(tmp_path / "a.docx")
    words = {w.text: w for w in parse_docx(tmp_path / "a.docx").pages[0].words}
    assert words["ACME"].cell == "T1.L1.C1" and words["FACTURE"].cell == "T1.L1.C2"
    assert words["FACTURE"].bbox[0] > 600  # aligné à droite dans la 2e colonne
    assert words["234,00"].bbox[2] > 850  # contre le taquet droit
    assert words["ICE"].bbox[1] > 900 and words["ICE"].cell == "pied §1"  # pied de page en bas


def test_docx_generator_labels(tmp_path):
    from veridoc.synth.docx_pro import generate_docx_invoice

    for seed in range(12):
        doc = generate_docx_invoice(seed, tmp_path, keep=False)
        assert doc.stats["mismatch"] == 0
        labels = {w.label[2:] for p in doc.pages for w in p.words if w.label != "O"}
        assert {"VENDOR_NAME", "TOTAL", "ITEM_PRICE", "INVOICE_NUMBER", "CUSTOMER_NAME"} <= labels


def test_word_exam_builds(tmp_path):
    from veridoc.exam.word_exam import build_exam

    docs = build_exam(tmp_path)
    totals = [" ".join(w.text for w in d.pages[0].words if w.label[2:] == "TOTAL") for d in docs]
    assert totals == ["789,60", "43 200,00", "5 000,00", "13 140,00"]
