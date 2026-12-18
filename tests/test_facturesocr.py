from veridoc.datasets.facturesocr import label_words

GT = {
    "invoice_number": "F2025-001",
    "date": "2025-07-24",
    "seller": {"name": "Becker", "address": "12, rue Guibert, 75001 Paris"},
    "client": {"name": "Charles Collet", "address": "3, avenue Hugo, 69001 Lyon"},
    "items": [
        {"description": "Prestation de conseil", "quantity": 4, "unit_price": 1529.39, "amount": 6117.56}
    ],
    "total_ht": 6117.56,
    "vat_rate": 20,
    "vat_amount": 1223.51,
    "total_ttc": 7341.07,
}


def line(y, *words):
    out, x = [], 50
    for w in words:
        out.append((w, (x, y, x + 10 * len(w), y + 12)))
        x += 10 * len(w) + 8
    return out


def test_label_words_finds_everything():
    words = (
        line(20, "Becker")
        + line(40, "12,", "rue", "Guilbert,")
        + line(60, "75001", "Paris")
        + line(80, "N°", "F2025-001", "Date", ":", "24/07/2025")
        + line(120, "Charles", "Collet")
        + line(140, "3,", "avenue", "Hugo,", "69001", "Lyon")
        + line(200, "Prestation", "de", "conseil", "4", "1", "529,39", "€", "6", "117,56", "€")
        + line(260, "Total", "HT", "6", "117,56", "€")
        + line(280, "TVA", "1", "223,51", "€")
        + line(300, "Total", "TTC", "7", "341,07", "€")
        + line(340, "Becker", "SIRET", "123")
    )
    labels, missing = label_words(words, GT)
    assert missing == []
    lab = dict(zip([w for w, _ in words], labels, strict=False))
    assert lab["F2025-001"] == "B-INVOICE_NUMBER" and lab["24/07/2025"] == "B-DATE"
    assert lab["Guilbert,"] == "I-VENDOR_ADDRESS"  # petite faute d'OCR tolérée
    assert labels[-3] == "O"  # nom du vendeur en pied de page
    i = [w for w, _ in words].index("7")
    assert labels[i : i + 3] == ["B-TOTAL", "I-TOTAL", "B-CURRENCY"]
    assert labels[[w for w, _ in words].index("4")] == "B-ITEM_QTY"
