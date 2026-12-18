from docx import Document as new_docx
from openpyxl import Workbook

from veridoc.extraction.normalize import normalize, normalize_amount, normalize_date
from veridoc.parsers import parse_file
from veridoc.parsers.xlsx import cell_text
from veridoc.synth.office_fr import gold_tokens, sample_invoice, transfer_labels, write_docx, write_xlsx


def test_docx_paragraphs_tables_and_alignment(tmp_path):
    d = new_docx()
    d.add_paragraph("ACME SARL")
    p = d.add_paragraph("Total TTC 120,00 €")
    p.alignment = 2  # droite
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Câble HDMI"
    t.rows[0].cells[1].text = "12,50"
    d.save(tmp_path / "a.docx")
    doc = parse_file(tmp_path / "a.docx")
    words = doc.pages[0].words
    expected = ["ACME", "SARL", "Total", "TTC", "120,00", "€", "Câble", "HDMI", "12,50"]
    assert [w.text for w in words] == expected
    assert words[0].bbox[1] < words[2].bbox[1] < words[6].bbox[1]  # lignes de haut en bas
    assert words[2].bbox[0] > 400  # paragraphe aligné à droite
    assert words[8].bbox[0] > words[7].bbox[0]  # 2e colonne à droite de la 1re


def test_xlsx_positions_cells_and_formats(tmp_path):
    from datetime import date
    wb = Workbook()
    ws = wb.active
    ws.title = "F"
    ws["A1"] = "Fournisseur Durand"
    ws["E1"] = date(2026, 3, 12)
    ws["E3"] = 1234.5
    wb.save(tmp_path / "a.xlsx")
    doc = parse_file(tmp_path / "a.xlsx")
    words = {w.text: w for w in doc.pages[0].words}
    assert "12/03/2026" in words and "234,50" in words
    assert words["12/03/2026"].cell == "F!E1"
    assert words["12/03/2026"].bbox[0] > words["Fournisseur"].bbox[0]
    assert words["234,50"].bbox[1] > words["12/03/2026"].bbox[1]
    assert cell_text(3.0) == "3" and cell_text(None) == ""


def test_normalize():
    assert normalize_amount("1 234,56 €") == "1234.56"
    assert normalize_amount("1.234,56") == "1234.56"
    assert normalize_date("1er mars 2025") == "2025-03-01"
    assert normalize_date("31/02/2026") is None
    assert normalize("VENDOR_NAME", "  ACME   SA ") == "ACME SA"


def test_synthetic_office_gold_labels(tmp_path):
    inv = sample_invoice(1)
    for kind, write in (("docx", write_docx), ("xlsx", write_xlsx)):
        path = tmp_path / f"f.{kind}"
        segs = write(inv, path)
        doc = transfer_labels(parse_file(path), gold_tokens(segs))
        fields = {f.name: f.value for f in doc.fields}
        assert fields["VENDOR_NAME"] == inv["vendor"], kind
        assert fields["INVOICE_NUMBER"] == inv["number"], kind
        assert normalize_amount(fields["TOTAL"]) == str(inv["total"]), kind
        assert len([f for f in doc.fields if f.name == "VENDOR_ADDRESS"]) == 1, kind
