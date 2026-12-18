import random

import numpy as np
import torch
from PIL import Image

from veridoc.ocr.charset import CHARS, decode, encode
from veridoc.ocr.data import crop_segment, det_target
from veridoc.ocr.detect import boxes_from_map, components, iou, match_boxes, quads_from_map
from veridoc.ocr.geometry import quad_box, rotate_points
from veridoc.ocr.models import Detector, Recognizer
from veridoc.ocr.pipeline import ctc_words, reading_order


def test_charset_roundtrip():
    t = "Facture N° 2024-017 : 1 250,00 € TTC — éàçœ"
    assert decode(encode(t)) == t


def test_components_8_connected():
    m = np.zeros((10, 20), bool)
    m[1:3, 1:5] = True
    m[3, 5] = True  # touche en diagonale -> même composante
    m[6:9, 10:18] = True
    got = sorted(components(m))
    assert got == [(1, 1, 6, 4, 9), (10, 6, 18, 9, 24)]


def test_boxes_from_map_undoes_shrink():
    gold = [[100, 100, 400, 130], [500, 100, 700, 130], [100, 200, 300, 224]]
    m = det_target(gold, 1024, 512)
    pred = boxes_from_map(m)
    assert len(pred) == 3
    assert match_boxes(pred, gold, 0.7) == 3


def test_ctc_words_positions():
    C = len(CHARS) + 1
    seq = [0, encode("A")[0], encode("A")[0], 0, encode("b")[0], 0, encode(" ")[0], 0, encode("7")[0], 0]
    p = np.full((len(seq), C), 0.001)
    for t, c in enumerate(seq):
        p[t, c] = 0.9
    words = ctc_words(p)
    assert [w[0] for w in words] == ["Ab", "7"]
    assert words[0][1:3] == (1, 4) and words[1][1:3] == (8, 8)


def test_reading_order_lines():
    boxes = [[300, 12, 400, 30], [10, 10, 100, 30], [10, 50, 100, 70]]
    lines = reading_order(boxes)
    assert lines == [[1, 0], [2]]


def test_shapes_and_crop():
    r, d = Recognizer().eval(), Detector().eval()
    with torch.no_grad():
        assert r(torch.ones(2, 1, 32, 100)).shape[:2] == (2, 25)
        assert d(torch.ones(1, 1, 64, 96)).shape == (1, 1, 32, 48)
    img = Image.new("L", (400, 100), 255)
    a = crop_segment(img, (50, 40, 250, 60), random.Random(0))
    assert a.shape[0] == 32
    assert iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0


def test_tilted_lines_stay_separate():
    """Photo penchée de 5° : deux longues lignes proches ne doivent pas se coller (v14.1)."""
    import math

    ang = math.radians(5)
    gold = []
    for y in (200, 240):
        q = [(100, y), (900, y), (900, y + 24), (100, y + 24)]
        gold.append(rotate_points(q, -ang, 500, 400))
    m = det_target(gold, 1024, 800)
    quads, page = quads_from_map(m)
    assert len(quads) == 2
    assert abs(math.degrees(page) - 5) < 0.5
    assert match_boxes([quad_box(q) for q in quads], [quad_box(q) for q in gold], 0.8) == 2


def test_crop_straightens_quad():
    import math

    img = Image.new("L", (600, 300), 255)
    from PIL import ImageDraw

    ImageDraw.Draw(img).rectangle((100, 100, 500, 130), fill=0)
    rot = img.rotate(-4, fillcolor=255, center=(300, 150))  # tourne de +4° (sens des y vers le bas)
    q = rotate_points([(100, 100), (500, 100), (500, 130), (100, 130)], -math.radians(4), 300, 150)
    a = crop_segment(rot, q)
    # milieu du crop : noir sur toute la largeur utile, bords haut / bas blancs
    assert a[16, a.shape[1] // 4 : 3 * a.shape[1] // 4].mean() < 60
    assert a[0].mean() > 200 and a[-1].mean() > 200


def test_synthetic_lines():
    import glob

    from veridoc.ocr.charset import clean
    from veridoc.ocr.lines import coverage, make_line

    fonts = [f for f in glob.glob("/usr/share/fonts/**/*.ttf", recursive=True) if coverage(f)][:5]
    if not fonts:
        import pytest

        pytest.skip("aucune police système")
    rng = random.Random(3)
    got = [make_line(rng, fonts, ["Total HT : 1 250,00 MAD"]) for _ in range(20)]
    got = [g for g in got if g]
    assert len(got) >= 15
    for a, t in got:
        assert a.shape[0] == 32 and a.dtype == np.uint8
        assert t == clean(t) and "−" not in t


def test_noise_words():
    from veridoc.ocr.pipeline import is_noise

    assert is_noise("omemeeeeeeeeeeeeeeeeeeeeee", 0.9)
    assert is_noise("Total", 0.1)
    assert not is_noise("Casablanca-Settat", 0.9)
    assert is_noise("22222.", 0.9) and is_noise("−−–––=»==~-", 0.9) and is_noise("−2222", 0.9)
    assert not is_noise("100000000", 0.9) and not is_noise("-", 0.9) and not is_noise("1.000", 0.9)
    assert not is_noise("000,00", 0.9)


def test_table_borders_and_nested():
    from veridoc.ocr.pipeline import drop_nested, strip_borders

    assert strip_borders("12|") == "12" and strip_borders("3[") == "3" and strip_borders("€|") == "€"
    assert strip_borders("|") == "" and strip_borders("Total") == "Total" and strip_borders("a|") == "a|"
    big = [(0, 0), (100, 0), (100, 20), (0, 20)]
    small = [(10, 5), (20, 5), (20, 15), (10, 15)]
    other = [(0, 40), (50, 40), (50, 60), (0, 60)]
    assert drop_nested([big, small, other]) == [big, other]


def test_missing_qty_is_computed():
    from veridoc.extraction.assemble import _fill_qty

    row = {"qty": None, "unit_price": "260.40", "price": "781.20"}
    _fill_qty(row)
    assert row["qty"] == "3 (calculée)"
    row = {"qty": None, "unit_price": "260.40", "price": "700.00"}
    _fill_qty(row)
    assert row["qty"] is None


def test_word_extents_uses_ink_not_frames():
    from veridoc.ocr.pipeline import word_extents

    # chiffre seul : la trame CTC tombe dans la marge (trame 0), l'encre est en 11-20
    assert word_extents([(11, 20)], [(0, 0)], 29) == [(11.0, 20.0)]
    # deux mots collés dans une même tache : coupés à mi-chemin des centres
    (a0, a1), (b0, b1) = word_extents([(0, 40)], [(1, 3), (7, 9)], 40)
    assert a0 == 0 and b1 == 40 and a1 == b0 == 22  # centres 10 et 34
    # trait de tableau loin de tout mot : ignoré
    assert word_extents([(4, 12), (90, 92)], [(1, 2)], 100) == [(4.0, 12.0)]
