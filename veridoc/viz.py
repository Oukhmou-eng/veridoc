"""Visualiseur : dessine les boîtes des mots, colorées par champ. Ton meilleur outil de débogage."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from veridoc.labels import FIELDS
from veridoc.schema import SCALE, Page

# palette lisible, un ton par champ ; "O" en gris clair
_PALETTE = [
    (230, 25, 75), (60, 180, 75), (0, 130, 200), (245, 130, 48), (145, 30, 180),
    (70, 240, 240), (240, 50, 230), (210, 245, 60), (0, 128, 128), (170, 110, 40),
    (128, 0, 0), (0, 0, 128), (128, 128, 0), (255, 140, 140), (100, 200, 255), (128, 128, 128),
    (255, 190, 0), (90, 60, 200),
]
COLORS = {f: _PALETTE[i % len(_PALETTE)] for i, f in enumerate(FIELDS)}
GREY = (190, 190, 190)
LEGEND_WIDTH = 260  # bande blanche à droite de la page, pour que la légende ne cache rien

# Polices TrueType avec accents, essayées dans l'ordre (Fedora, Debian/Ubuntu, matplotlib, Windows)
_FONT_CANDIDATES = [
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/liberation-sans/LiberationSans-Regular.ttf",
    "DejaVuSans.ttf",
    "arial.ttf",
]


def _font(size: int) -> ImageFont.ImageFont:
    candidates = list(_FONT_CANDIDATES)
    try:  # matplotlib embarque DejaVuSans : solution de secours fiable
        import matplotlib

        candidates.insert(0, str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"))
    except ImportError:
        pass
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def draw_page(page: Page, out_path: str | Path, size: int = 1000) -> Path:
    """Dessine la page. Utilise l'image d'origine si elle existe, sinon un fond blanc."""
    has_image = bool(page.image_path and Path(page.image_path).exists())
    if has_image:
        src = Image.open(page.image_path).convert("RGB")
    else:
        ratio = page.height / page.width if page.width else 1.4
        src = Image.new("RGB", (size, max(1, round(size * ratio))), "white")
    w, h = src.size
    img = Image.new("RGB", (w + LEGEND_WIDTH, h), "white")
    img.paste(src, (0, 0))
    draw = ImageDraw.Draw(img)
    draw.line((w, 0, w, h), fill=GREY)
    font = _font(max(11, w // 85))
    legend_font = _font(16)

    for word in page.words:
        x0, y0, x1, y1 = word.bbox
        box = (x0 * w / SCALE, y0 * h / SCALE, x1 * w / SCALE, y1 * h / SCALE)
        field = word.label.partition("-")[2]
        color = COLORS.get(field, GREY)
        if has_image and not field:
            continue  # sur une vraie page, on ne dessine que les champs : le texte reste lisible
        draw.rectangle(box, outline=color, width=3 if field else 1)
        if not has_image:
            draw.text((box[0] + 2, box[1]), word.text, fill=(0, 0, 0), font=font)

    # légende des champs présents
    present = sorted({wd.label.partition("-")[2] for wd in page.words} - {""})
    for i, field in enumerate(present):
        y = 16 + i * 26
        draw.rectangle((w + 14, y, w + 32, y + 18), fill=COLORS[field])
        draw.text((w + 40, y), field, fill=(0, 0, 0), font=legend_font)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path
