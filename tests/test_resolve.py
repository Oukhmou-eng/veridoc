from veridoc.agents.verifier import verify
from veridoc.extraction.infer import ExtractedField
from veridoc.extraction.resolve import resolve_fields
from veridoc.schema import Document, Page, Word


def document(*rows):
    words = [Word(text, (x, y, x + 50, y + 10)) for text, x, y in rows]
    return Document(id="test", source="user", split="test", pages=[Page(1, 1000, 1000, words)])


def prediction(doc, key, i):
    w = doc.pages[0].words[i]
    return ExtractedField(key, w.text, w.text, 0.97, 1, w.bbox, [i])


def test_roles_and_dates_from_labels():
    doc = document(("Client", 10, 10), ("Vendeur", 500, 10),
                   ("Alpha", 10, 30), ("SA", 65, 30), ("Beta", 500, 30),
                   ("Date", 10, 60), ("d’émission", 65, 60), ("05/11/2025", 120, 60),
                   ("Échéance", 10, 80), ("06/12/2025", 120, 80))
    fields = resolve_fields(doc, [prediction(doc, "VENDOR_NAME", 2), prediction(doc, "DATE", 8)])
    result = {f.name: f for f in fields}
    assert result["VENDOR_NAME"].value == "Beta"
    assert result["CUSTOMER_NAME"].value == "Alpha SA"
    assert result["CUSTOMER_NAME"].word_ids == [2, 3]
    assert result["CUSTOMER_NAME"].bbox == (10, 30, 115, 40)
    assert result["DATE"].value == "2025-11-05"
    assert result["DUE_DATE"].value == "2025-12-06"
    assert any(c.rule == "arbitrage" for c in verify([f.to_dict() for f in fields]))


def test_items_and_pages_kept_despite_repeated_amounts():
    doc = document(("10", 10, 10), ("10", 10, 30), ("Total", 10, 50), ("TVA", 65, 50), ("20", 200, 50))
    doc.pages.append(Page(2, 1000, 1000, []))
    items = [prediction(doc, "ITEM_PRICE", i) for i in (0, 1)]
    tax = prediction(doc, "TAX", 4)
    tax2 = prediction(doc, "TAX", 0)
    tax2.page = 2
    fields = resolve_fields(doc, items + [prediction(doc, "TAX", 0), tax, tax, tax2])
    assert fields[:2] == items
    assert [(f.page, f.value) for f in fields[2:]] == [(1, "20"), (2, "10")]
    assert fields[2].review_reason


def test_reference_and_delivery_are_not_invoice_dates():
    doc = document(("Avoir", 10, 10), ("AV-123", 10, 30), ("Livré", 10, 60),
                   ("le", 65, 60), ("10/10/2025", 120, 60), ("Code", 10, 90),
                   ("client", 65, 90), ("CL0021", 120, 90))
    fields = resolve_fields(doc, [prediction(doc, "DUE_DATE", 4), prediction(doc, "INVOICE_NUMBER", 4)])
    assert [(f.name, f.value) for f in fields] == [("INVOICE_NUMBER", "AV-123")]
