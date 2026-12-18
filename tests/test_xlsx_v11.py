from datetime import date

from openpyxl import Workbook

from veridoc.parsers.xlsx import format_value, parse_xlsx


def test_number_formats():
    assert format_value(1234.5, '#,##0.00 "MAD"') == "1 234,50 MAD"
    assert format_value(0.2, "0%") == "20 %"
    assert format_value(1234.5, "#,##0.00 €") == "1 234,50 €"
    assert format_value(date(2026, 12, 5), "d mmmm yyyy") == "5 décembre 2026"
    assert format_value(date(2026, 12, 5), "yyyy-mm-dd") == "05/12/2026"


def test_formulas_merged_and_hidden(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "FACTURE"
    ws.merge_cells("A1:D1")
    ws["A1"].alignment = ws["A1"].alignment.copy(horizontal="center")
    ws["B3"], ws["C3"] = 3, 12.5
    ws["D3"] = "=B3*C3"
    ws["D4"] = "=ROUND(SUM(D3:D3)*20%,2)"
    ws["E3"] = "caché"
    ws.column_dimensions["E"].hidden = True
    wb.save(tmp_path / "f.xlsx")
    words = {w.text: w for w in parse_xlsx(tmp_path / "f.xlsx").pages[0].words}
    assert "37,50" in words and "7,50" in words and "caché" not in words
    assert words["FACTURE"].bbox[0] > 100  # centré sur la zone fusionnée A1:D1


def test_xlsx_generator_labels(tmp_path):
    from veridoc.synth.xlsx_pro import generate_xlsx_invoice

    for seed in range(20):
        doc = generate_xlsx_invoice(seed, tmp_path, keep=False)
        assert doc.stats["mismatch"] == 0
        labels = {w.label[2:] for p in doc.pages for w in p.words if w.label != "O"}
        assert {"VENDOR_NAME", "TOTAL", "ITEM_PRICE", "INVOICE_NUMBER"} <= labels


def test_excel_exam_builds(tmp_path):
    from veridoc.exam.excel_exam import build_exam

    docs = build_exam(tmp_path)
    assert len(docs) == 4
    totals = [" ".join(w.text for w in d.pages[0].words if w.label[2:] == "TOTAL") for d in docs]
    assert totals == ["4 263,00", "69 750,00", "84 720,00", "4822,02"]
