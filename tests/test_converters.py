import json

from veridoc.datasets.cord import convert_cord
from veridoc.datasets.hf_bio import convert_funsd, convert_sroie

SROIE_NAMES = ["O", "B-COMPANY", "I-COMPANY", "B-DATE", "I-DATE", "B-ADDRESS", "I-ADDRESS",
               "B-TOTAL", "I-TOTAL"]
FUNSD_NAMES = ["O", "B-HEADER", "I-HEADER", "B-QUESTION", "I-QUESTION", "B-ANSWER", "I-ANSWER"]


def test_sroie_record():
    rec = {"id": "7", "words": ["ACME", "SDN", "BHD", "TOTAL", "9.00"],
           "bboxes": [[10, 10, 90, 30], [95, 10, 140, 30], [145, 10, 190, 30],
                      [10, 900, 80, 920], [700, 900, 780, 920]],
           "ner_tags": [1, 2, 2, 0, 7]}
    doc = convert_sroie(rec, SROIE_NAMES, "train")
    assert doc.id == "sroie-train-7"
    assert [w.label for w in doc.pages[0].words] == [
        "B-VENDOR_NAME", "I-VENDOR_NAME", "I-VENDOR_NAME", "O", "B-TOTAL"]
    assert [(f.name, f.value, f.word_ids) for f in doc.fields] == [
        ("VENDOR_NAME", "ACME SDN BHD", [0, 1, 2]), ("TOTAL", "9.00", [4])]


def test_sroie_pixel_boxes_are_normalized():
    rec = {"id": 1, "words": ["X"], "bboxes": [[0, 0, 1200, 1600]], "ner_tags": [0]}
    doc = convert_sroie(rec, SROIE_NAMES, "test", width=2400, height=3200)
    assert doc.pages[0].words[0].bbox == (0, 0, 500, 500)


def test_funsd_record():
    rec = {"id": "0", "words": ["Date:", "12/03/98"], "bboxes": [[10, 10, 50, 20], [60, 10, 120, 20]],
           "ner_tags": [3, 5]}
    doc = convert_funsd(rec, FUNSD_NAMES, "test")
    assert [w.label for w in doc.pages[0].words] == ["B-KEY", "B-VALUE"]


def _quad(x0, y0, x1, y1):
    return {"x1": x0, "y1": y0, "x2": x1, "y2": y0, "x3": x1, "y3": y1, "x4": x0, "y4": y1}


def test_cord_record():
    gt = {"meta": {"image_size": {"width": 500, "height": 1000}},
          "valid_line": [
              {"category": "menu.nm", "group_id": 1,
               "words": [{"text": "NASI", "quad": _quad(10, 100, 60, 120), "is_key": 0},
                         {"text": "GORENG", "quad": _quad(65, 100, 140, 120), "is_key": 0}]},
              {"category": "menu.price", "group_id": 1,
               "words": [{"text": "25,000", "quad": _quad(400, 100, 480, 120), "is_key": 0}]},
              {"category": "total.total_price", "group_id": 2,
               "words": [{"text": "TOTAL", "quad": _quad(10, 800, 80, 820), "is_key": 1},
                         {"text": "25,000", "quad": _quad(400, 800, 480, 820), "is_key": 0}]},
              {"category": "total.cashprice", "group_id": 3,
               "words": [{"text": "50,000", "quad": _quad(400, 850, 480, 870), "is_key": 0}]},
          ]}
    doc = convert_cord({"ground_truth": json.dumps(gt)}, "train", 3)
    words = doc.pages[0].words
    assert [w.label for w in words] == ["B-ITEM_DESC", "I-ITEM_DESC", "B-ITEM_PRICE", "O", "B-TOTAL", "O"]
    assert words[0].bbox == (20, 100, 120, 120)
    assert [(f.name, f.value) for f in doc.fields] == [
        ("ITEM_DESC", "NASI GORENG"), ("ITEM_PRICE", "25,000"), ("TOTAL", "25,000")]
