from veridoc.ocr.align import align_labels


def q(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def test_align_split_and_merge():
    gold = [q(0, 0, 50, 10), q(60, 0, 100, 10), q(0, 20, 40, 30)]
    labels = ["B-TOTAL", "I-TOTAL", "O"]
    # l'OCR coupe le 1er mot en deux, lit le 2e, et lit un mot hors de tout vrai mot
    ocr = [q(0, 0, 24, 10), q(26, 0, 50, 10), q(60, 0, 100, 10), q(200, 200, 230, 210)]
    assert align_labels(ocr, gold, labels) == ["B-TOTAL", "I-TOTAL", "I-TOTAL", "O"]


def test_align_missing_first_word():
    gold = [q(0, 0, 50, 10), q(60, 0, 100, 10)]
    labels = ["B-VENDOR_NAME", "I-VENDOR_NAME"]
    assert align_labels([q(60, 0, 100, 10)], gold, labels) == ["B-VENDOR_NAME"]


def test_align_keeps_continuation_line():
    # désignation sur 2 lignes, prix de la 1re ligne lu entre les deux
    gold = [q(0, 0, 40, 10), q(300, 0, 340, 10), q(0, 15, 40, 25)]
    labels = ["B-ITEM_DESC", "B-ITEM_PRICE", "I-ITEM_DESC"]
    assert align_labels(gold, gold, labels) == labels
