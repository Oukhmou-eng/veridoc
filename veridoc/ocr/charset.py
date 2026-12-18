"""Alphabet du lecteur OCR : tout ce qu'on trouve sur une facture française / marocaine.

Index 0 = « blank » (CTC). Un caractère inconnu est lu comme « ? ».
"""

from __future__ import annotations

import unicodedata

CHARS = (
    " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]_abcdefghijklmnopqrstuvwxyz|~"
    "€£°§²³µ×÷«»–—’‘“”•…"
    "àâäçéèêëîïôöùûüÿœæÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸŒÆñÑáíóúÁÍÓÚãõøåØÅ"
    "ºª±√∅Ø−"
)
CHARS = "".join(dict.fromkeys(CHARS))  # sans doublon, ordre gardé
INDEX = {c: i + 1 for i, c in enumerate(CHARS)}
UNKNOWN = INDEX["?"]
N_CLASSES = len(CHARS) + 1


def clean(text: str) -> str:
    """Normalise ce qui n'est pas dans l'alphabet : espaces spéciales, ligatures, (cid:…)."""
    t = unicodedata.normalize("NFC", text).replace(" ", " ").replace(" ", " ")
    return "".join(c if c in INDEX else "?" for c in t)


def encode(text: str) -> list[int]:
    return [INDEX.get(c, UNKNOWN) for c in clean(text)]


def decode(ids: list[int]) -> str:
    return "".join(CHARS[i - 1] for i in ids if 0 < i <= len(CHARS))
