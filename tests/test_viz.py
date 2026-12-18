from PIL import Image

from veridoc.schema import Page, Word
from veridoc.viz import draw_page


def test_draw_page_without_image(tmp_path):
    page = Page(number=1, width=600, height=800,
                words=[Word("Total", (10, 900, 80, 920)), Word("12,50", (100, 900, 160, 920), "B-TOTAL")])
    out = draw_page(page, tmp_path / "p.png")
    img = Image.open(out)
    assert img.size == (1000 + 260, 1333)
