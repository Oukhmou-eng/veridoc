"""Lignes de texte synthétiques pour le lecteur OCR, dans BEAUCOUP de polices (v15).

Pourquoi : les factures générées n'utilisent que 3 polices PDF (Helvetica, Times, Courier). Le lecteur
v14.1 fait 0,3 % d'erreurs sur elles, mais 4,8 % sur plusFacteurs, dont les polices sont autres
(italiques, chiffres « elzéviriens » qui descendent sous la ligne, capitales accentuées, puces •).

Chaque ligne : un texte (morceaux de vraies factures générées, ou montants / dates / codes / titres en
capitales inventés), une police au hasard (data/fonts + polices du système), une taille, une graisse,
parfois italique / blanc sur fond foncé / soulignée / traits de tableau, puis les mêmes défauts qu'un scan
(flou, bruit, JPEG, perte de résolution). Sortie : 32 px de haut, comme crop_segment.
"""

from __future__ import annotations

import io
import os
import random
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from veridoc.ocr.charset import CHARS, clean
from veridoc.ocr.data import MAX_REC_W
from veridoc.ocr.models import REC_HEIGHT

ROOT = Path(__file__).resolve().parents[2]
FONT_DIRS = [
    ROOT / "data" / "fonts",
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path.home() / ".local" / "share" / "fonts",
    Path.home() / ".fonts",
]
_SKIP = (
    "emoji",
    "symbol",
    "dingbat",
    "math",
    "ipa",
    "cjk",
    "arabic",
    "hebrew",
    "devanagari",
    "music",
    "wingding",
    "webdings",
    "openSymbol".lower(),
    "kacst",
    "lohit",
    "thai",
    "khmer",
    "ethiopic",
)
_CORE = "aeimnoAEMN0123456789éèàçÉ,.:/-"


def find_fonts(dirs=None) -> list[str]:
    """Fichiers de police utilisables (latin + accents français) trouvés dans les dossiers."""
    out = []
    for d in dirs or FONT_DIRS:
        d = Path(d)
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if p.suffix.lower() not in (".ttf", ".otf") or any(s in p.name.lower() for s in _SKIP):
                continue
            if coverage(str(p)) is not None:
                out.append(str(p))
    return out


@cache
def coverage(path: str) -> frozenset[str] | None:
    """Caractères de l'alphabet OCR que la police sait dessiner (None si elle ne convient pas)."""
    try:
        f = ImageFont.truetype(path, 24)
    except Exception:
        return None

    def mask(c: str) -> bytes:
        m = f.getmask(c)
        return bytes(m) + bytes(str(m.size), "ascii")

    try:
        missing = {mask(""), mask("\U0010fffd")}  # cases vides (« tofu ») de la police
    except Exception:
        return None
    ok = set()
    for c in CHARS:
        if c == " ":
            ok.add(c)
            continue
        try:
            m = mask(c)
        except Exception:
            continue
        if m not in missing and any(m[:-4]):
            ok.add(c)
    if not all(c in ok for c in _CORE):
        return None
    # police « décorative » où toutes les lettres se ressemblent : on écarte
    if mask("a") == mask("b") or mask("0") == mask("8"):
        return None
    return frozenset(ok)


def _font(path: str, size: int, rng: random.Random) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(path, size)
    try:
        names = f.get_variation_names()
    except Exception:
        names = []
    if names:
        # graisses lisibles surtout ; parfois très fin / très gras
        pick = [n for n in names if not any(k in n.lower() for k in (b"thin", b"hairline"))] or names
        try:
            f.set_variation_by_name(rng.choice(pick))
        except Exception:
            pass
    return f


# ------------------------------------------------------------------------------------------- textes

_WORDS = (
    "Facture Avoir Devis Note Honoraires Date Échéance Total HT TVA TTC Net Payer Montant Désignation "
    "Quantité Prix Unitaire Remise Acompte Solde Client Fournisseur Adresse Référence Commande Livraison "
    "Règlement Virement Chèque Banque RIB IBAN ICE RC Patente Capital SARL SA Siège Téléphone Contrat "
    "Période Consommation Électricité Eau Forfait Mission Phase Étude Contrôle Ingénierie Maître Ouvrage "
    "Société Générale Marché Prestation Main d'œuvre Matériel Fourniture Transport Frais Timbre Arrêtée "
    "présente somme dirhams euros centimes Casablanca Rabat Marrakech Tanger Fès Agadir Meknès Oujda Kénitra "
    "Boulevard Avenue Rue Quartier Résidence Immeuble Appartement Lotissement Zone Industrielle Hay"
).split()
_CAPS = (
    "NET À PAYER",
    "TOTAL TTC",
    "MONTANT HT",
    "RÉCAPITULATIF",
    "DÉSIGNATION",
    "CONTRÔLE",
    "ÉCHÉANCE",
    "FACTURE N°",
    "RÈGLEMENT",
    "SOCIÉTÉ",
    "ÉTUDES",
    "PÉRIODE",
    "QUANTITÉ",
    "RÉFÉRENCE",
    "ARRÊTÉE",
    "MAÎTRE D'OUVRAGE",
    "DÛ",
    "TÉLÉPHONE",
    "ÉLECTRICITÉ",
    "ÎLE",
    "PRÉLÈVEMENT",
    "REÇU",
    "AÏN SEBAÂ",
)


def _amount(rng: random.Random) -> str:
    v = rng.choice([rng.uniform(0, 100), rng.uniform(0, 10_000), rng.uniform(0, 2_000_000)])
    sep = rng.choice([" ", " ", ".", ""])
    ent = f"{int(v):,}".replace(",", sep)
    s = f"{ent},{int(v * 100) % 100:02d}" if rng.random() < 0.85 else ent
    if rng.random() < 0.12:
        s = rng.choice(["−", "-", "- "]) + s
    if rng.random() < 0.45:
        s += rng.choice([" MAD", " DH", " Dhs", " €", " EUR", " DHS", "€"])
    return s


def _code(rng: random.Random) -> str:
    L = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    p = "".join(rng.choice(L) for _ in range(rng.randint(1, 4)))
    parts = [p, str(rng.randint(2019, 2027)), f"{rng.randint(1, 99999):0{rng.randint(2, 6)}d}"]
    if rng.random() < 0.5:
        parts.pop(1)
    return rng.choice(["-", "/", "", " "]).join(parts)


def _date(rng: random.Random) -> str:
    d, m, y = rng.randint(1, 28), rng.randint(1, 12), rng.randint(2019, 2027)
    mois = [
        "janvier",
        "février",
        "mars",
        "avril",
        "mai",
        "juin",
        "juillet",
        "août",
        "septembre",
        "octobre",
        "novembre",
        "décembre",
    ]
    return rng.choice(
        [
            f"{d:02d}/{m:02d}/{y}",
            f"{d:02d}-{m:02d}-{y}",
            f"{d:02d}.{m:02d}.{y % 100:02d}",
            f"{d} {mois[m - 1]} {y}",
            f"{d:02d}/{m:02d}/{y % 100:02d}",
        ]
    )


def _digits(rng: random.Random) -> str:
    n = rng.randint(4, 16)
    s = "".join(rng.choice("0123456789") for _ in range(n))
    if rng.random() < 0.4:
        s = " ".join(s[i : i + rng.randint(2, 4)] for i in range(0, len(s), 3))
    return s


def _random_chars(rng: random.Random) -> str:
    """Suite au hasard dans tout l'alphabet : les caractères rares apparaissent aussi."""
    return "".join(
        rng.choice(CHARS[1:]) if rng.random() > 0.15 else " " for _ in range(rng.randint(3, 18))
    ).strip()


def make_text(rng: random.Random, corpus: list[str]) -> str:
    r = rng.random()
    if corpus and r < 0.45:
        t = rng.choice(corpus)
    elif corpus and r < 0.55:
        t = rng.choice(corpus).upper()
    elif corpus and r < 0.65:
        t = rng.choice([" • ", " | ", " - ", " — ", " · "]).join(
            rng.choice(corpus) for _ in range(rng.randint(2, 3))
        )
    elif r < 0.85:
        bits = []
        for _ in range(rng.randint(1, 4)):
            k = rng.random()
            if k < 0.3:
                bits.append(_amount(rng))
            elif k < 0.45:
                bits.append(_date(rng))
            elif k < 0.6:
                bits.append(_code(rng))
            elif k < 0.7:
                bits.append(_digits(rng))
            elif k < 0.85:
                bits.append(rng.choice(_CAPS))
            else:
                bits.append(" ".join(rng.choice(_WORDS) for _ in range(rng.randint(1, 3))))
        t = rng.choice([" ", " : ", " • ", "  "]).join(bits)
    elif r < 0.95:
        w = " ".join(rng.choice(_WORDS) for _ in range(rng.randint(1, 5)))
        t = w.upper() if rng.random() < 0.3 else w
        if rng.random() < 0.3:
            t = f"({t})"
    else:
        t = _random_chars(rng)
    t = clean(" ".join(t.split()))
    if len(t) > 70:  # morceau d'une longue ligne
        a = rng.randint(0, len(t) - 40)
        t = t[a : a + rng.randint(25, 70)].strip()
    return t or "Total"


# ------------------------------------------------------------------------------------------ rendu


def render_line(text: str, font_path: str, rng: random.Random) -> np.ndarray | None:
    size = rng.randint(16, 52)
    font = _font(font_path, size, rng)
    dark_bg = rng.random() < 0.12
    ink = rng.randint(0, 90) if not dark_bg else rng.randint(200, 255)
    paper = rng.randint(200, 255) if not dark_bg else rng.randint(30, 110)
    stroke = 1 if rng.random() < 0.08 and size > 22 else 0  # faux gras
    spacing = rng.random() < 0.08  # lettres espacées (titres)

    pad = size
    if spacing:
        extra = rng.uniform(0.05, 0.35) * size
        width = int(sum(font.getlength(c) + extra for c in text)) + 2 * pad
    else:
        width = int(font.getlength(text)) + 2 * pad
    height = int(size * 2.2)
    img = Image.new("L", (max(width, 8), height), paper)
    d = ImageDraw.Draw(img)
    base_y = int(size * 0.5)
    if spacing:
        x = pad
        for c in text:
            d.text((x, base_y), c, font=font, fill=ink, stroke_width=stroke, stroke_fill=ink)
            x += font.getlength(c) + extra
    else:
        d.text((pad, base_y), text, font=font, fill=ink, stroke_width=stroke, stroke_fill=ink)
    bbox = d.textbbox((pad, base_y), text, font=font, stroke_width=stroke)
    if spacing:
        bbox = (pad, bbox[1], int(x), bbox[3])
    # hauteur de ligne de la police (pas celle du texte : « ... » doit garder sa place)
    asc, desc = font.getmetrics()
    y0, y1 = base_y + (font.getbbox("É")[1] if rng.random() < 0.5 else 0), base_y + asc + desc
    y0, y1 = min(y0, bbox[1]), max(y1, bbox[3])
    if rng.random() < 0.05:  # souligné
        uy = base_y + asc + max(1, desc // 3)
        d.line((bbox[0], uy, bbox[2], uy), fill=ink, width=max(1, size // 14))
    if rng.random() < 0.12:  # fausse italique (police droite penchée)
        k = rng.uniform(-0.25, 0.25)
        img = img.transform(
            img.size, Image.AFFINE, (1, k, -k * height / 2, 0, 1, 0), resample=Image.BILINEAR, fillcolor=paper
        )
    h = y1 - y0
    # marges comme crop_segment, plus parfois des traits de tableau tout près
    mx0, mx1 = rng.uniform(0.05, 0.35) * h, rng.uniform(0.05, 0.35) * h
    my0, my1 = rng.uniform(0.0, 0.18) * h, rng.uniform(0.0, 0.18) * h
    box = [bbox[0] - mx0, y0 - my0, bbox[2] + mx1, y1 + my1]
    if rng.random() < 0.1:
        dd = ImageDraw.Draw(img)
        for yy in (box[1] + 1, box[3] - 2):
            if rng.random() < 0.6:
                dd.line((0, yy, img.width, yy), fill=rng.randint(80, 200), width=1)
    # légère rotation / mauvais cadrage
    img = img.rotate(
        rng.uniform(-1.2, 1.2),
        resample=Image.BILINEAR,
        fillcolor=paper,
        center=((box[0] + box[2]) / 2, (box[1] + box[3]) / 2),
    )
    c = img.crop(tuple(int(round(v)) for v in box))
    a = np.asarray(c, dtype=np.float32)
    if rng.random() < 0.3:  # éclairage inégal
        a *= np.linspace(1 - rng.uniform(0, 0.25), 1, a.shape[1])[None, :] if rng.random() < 0.5 else 1
    a += np.random.default_rng(rng.randint(0, 2**31)).normal(0, rng.uniform(0, 10), a.shape)
    c = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    r = rng.uniform(0, 1.2) * size / 30
    if r > 0.3:
        c = c.filter(ImageFilter.GaussianBlur(r))
    if rng.random() < 0.4:  # basse résolution
        f = rng.uniform(0.35, 0.9)
        c = c.resize((max(4, int(c.width * f)), max(4, int(c.height * f))), Image.BILINEAR)
    if rng.random() < 0.6:
        buf = io.BytesIO()
        c.save(buf, "JPEG", quality=rng.randint(30, 92))
        c = Image.open(io.BytesIO(buf.getvalue())).convert("L")
    w = max(8, int(round(c.width * REC_HEIGHT / max(c.height, 1))))
    if w > MAX_REC_W:
        return None
    return np.asarray(c.resize((w, REC_HEIGHT), Image.BILINEAR), dtype=np.uint8)


def make_line(rng: random.Random, fonts: list[str], corpus: list[str]) -> tuple[np.ndarray, str] | None:
    text = make_text(rng, corpus)
    for _ in range(6):
        fp = rng.choice(fonts)
        cov = coverage(fp)
        if cov and all(c in cov for c in text):
            a = render_line(text, fp, rng)
            return (a, text) if a is not None else None
    return None


def fonts_or_die() -> list[str]:
    fonts = find_fonts()
    if len(fonts) < 10:
        raise SystemExit(
            f"Seulement {len(fonts)} polices trouvées. Lance d'abord : python scripts/get_fonts.py"
        )
    return fonts


if __name__ == "__main__":  # aperçu : python -m veridoc.ocr.lines
    rng = random.Random(0)
    fonts = fonts_or_die()
    print(len(fonts), "polices")
    rows = [r for r in (make_line(rng, fonts, []) for _ in range(30)) if r]
    W = max(a.shape[1] for a, _ in rows)
    sheet = np.full((len(rows) * 36, W), 128, np.uint8)
    for i, (a, t) in enumerate(rows):
        sheet[i * 36 : i * 36 + 32, : a.shape[1]] = a
        print(t)
    out = os.environ.get("OUT", str(ROOT / "runs" / "lines_preview.png"))
    Image.fromarray(sheet).save(out)
    print("->", out)
