from collections import Counter
from decimal import Decimal

from veridoc.parsers.pdf_digital import parse_pdf
from veridoc.synth.invoice_fr import fmt_amount, generate_invoice, split_for_template


def _amount(text: str) -> Decimal:
    return Decimal(text.replace(" ", "").replace(".", "").replace(",", "."))


def test_fmt_amount_french():
    assert fmt_amount(Decimal("1234.5")) == "1 234,50"
    assert fmt_amount(Decimal("0.125")) == "0,13"
    assert fmt_amount(Decimal("1234567.5"), 1) == "1234567,50"
    assert fmt_amount(Decimal("1234567.5"), 2) == "1.234.567,50"


def test_invoice_is_consistent_and_matches_pdf(tmp_path):
    for seed in range(5):
        doc = generate_invoice(seed, tmp_path)
        fields = {f.name: f.value for f in doc.fields}
        required = ("VENDOR_NAME", "VENDOR_ADDRESS", "CUSTOMER_NAME", "CUSTOMER_ADDRESS",
                    "INVOICE_NUMBER", "DATE", "SUBTOTAL", "TAX", "TOTAL")
        for name in required:
            assert name in fields, (seed, name)
        assert len([f for f in doc.fields if f.name == "CUSTOMER_ADDRESS"]) == 1
        assert _amount(fields["SUBTOTAL"]) + _amount(fields["TAX"]) == _amount(fields["TOTAL"])

        # les mots qu'on croit avoir écrits sont bien ceux que pdfplumber relit
        parsed = parse_pdf(tmp_path / f"{doc.id}.pdf")
        assert Counter(w.text for w in doc.pages[0].words) == Counter(w.text for w in parsed.pages[0].words)


def test_split_is_by_template():
    assert split_for_template("00000000") == "test"
    assert split_for_template("ffffffff") in ("train", "test")
    assert split_for_template("abcdef12") == split_for_template("abcdef12")
