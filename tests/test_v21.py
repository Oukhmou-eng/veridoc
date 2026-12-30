from veridoc.extraction.infer import ExtractedField
from veridoc.extraction.second_opinion import second_opinion
from veridoc.extraction.train import is_validation
from veridoc.schema import Document, Page, Word
from veridoc.synth.layouts import layouts


def test_layouts_reproducible_and_split_by_template():
    docs = list(layouts(301))
    assert docs[0] == next(layouts(1))
    assert docs[0].pages != docs[300].pages
    assert is_validation(docs[0]) == is_validation(docs[300])
    assert {is_validation(d) for d in docs} == {True, False}
    for d in docs:
        labels = {w.label for w in d.pages[0].words}
        assert {"B-INVOICE_NUMBER", "B-VENDOR_NAME", "B-CUSTOMER_NAME", "B-TOTAL"} <= labels


def test_second_opinion_preserves_items_and_checks_word_overlap():
    page = Page(1, 1000, 1000, [Word("Vendeur", (0, 0, 100, 20)), Word("Client", (500, 0, 600, 20))])
    doc = Document("test", "user", "test", [page])
    def field(name, text, index):
        return ExtractedField(name, text, text, 0.85, 1, (10, 10, 20, 20), [index])

    article = field("ITEM_DESC", "Article", 1)
    first = [article, field("VENDOR_NAME", "A", 2), field("VENDOR_NAME", "B", 3)]
    assert second_opinion(doc, first, lambda: None) == first
    first += [field("CUSTOMER_NAME", "C", 4), field("CUSTOMER_NAME", "D", 5)]
    assert second_opinion(doc, first, lambda: [field("VENDOR_NAME", "Article", 1)]) == first
    other = [field("VENDOR_NAME", "B", 3), field("CUSTOMER_NAME", "C", 4)]
    chosen = second_opinion(doc, first, lambda: other)
    assert article in chosen
    assert {f.text for f in chosen if f.review_reason} == {"B", "C"}
    page.words.pop()
    assert second_opinion(doc, first, lambda: None) == first
