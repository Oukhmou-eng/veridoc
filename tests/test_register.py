from datetime import date

from openpyxl import Workbook

from veridoc.extraction.register import match_header, read_register


def test_header_matching():
    assert match_header("Nom_Fournisseur")[0] == "VENDOR_NAME"
    assert match_header("ICE_Fournisseur")[0] is None
    assert match_header("Date d'échéance")[0] == "DUE_DATE"
    assert match_header("Date_Reception")[0] is None
    assert match_header("N° Fact.")[0] == "INVOICE_NUMBER"
    assert match_header("Mt HT")[0] == "SUBTOTAL"
    assert match_header("Frais_Transport_HT")[0] is None
    assert match_header("Taux TVA")[0] is None
    assert match_header("Montant TTC")[0] == "TOTAL"


def test_sales_journal_with_multi_line_invoices(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Journal ventes"
    ws["A1"] = "Journal des ventes — novembre 2026"
    heads = ["N° Fact.", "Date fact.", "Client", "Désignation", "Qté", "PU HT", "Mt HT", "Mt TVA", "Mt TTC"]
    for j, h in enumerate(heads, start=1):
        ws.cell(row=3, column=j, value=h)
    rows = [("F-101", date(2026, 11, 3), "Café Atlas", "Machine à café", 1, 4500, 4500, 900, 5400),
            ("F-101", date(2026, 11, 3), "Café Atlas", "Détartrant (x12)", 2, 60, 120, 24, 144),
            ("F-102", date(2026, 11, 5), "Hôtel Zénith", "Bouilloire inox", 10, 180, 1800, 360, 2160)]
    for i, row in enumerate(rows, start=4):
        for j, v in enumerate(row, start=1):
            ws.cell(row=i, column=j, value=v)
    ws["A8"] = "Total"
    ws["I8"] = "=SUM(I4:I6)"
    wb.save(tmp_path / "j.xlsx")
    reg = read_register(tmp_path / "j.xlsx")
    assert reg is not None and reg.header_row == 3
    assert [r.fields["INVOICE_NUMBER"].text for r in reg.records] == ["F-101", "F-102"]
    assert len(reg.records[0].items) == 2
    assert reg.records[0].fields["CUSTOMER_NAME"].text == "Café Atlas"
    assert reg.records[1].fields["DATE"].value == "2026-11-05"
    assert reg.records[1].fields["TOTAL"].cell == "Journal ventes!I6"
    assert reg.totals["TOTAL"] == "7704"


def test_invoice_is_not_a_register(tmp_path):
    from veridoc.synth.xlsx_pro import generate_xlsx_invoice

    for seed in range(15):
        generate_xlsx_invoice(seed, tmp_path)
    assert all(read_register(p) is None for p in tmp_path.glob("*.xlsx"))


def test_multi_line_amounts_are_summed(tmp_path):
    test_sales_journal_with_multi_line_invoices(tmp_path)
    reg = read_register(tmp_path / "j.xlsx")
    assert reg.records[0].fields["TOTAL"].value == "5544.00"
    assert reg.records[0].checks[0].endswith("ok")
