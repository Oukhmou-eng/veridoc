"""Jeu « facturesocr » -> données d'entraînement de l'extraction (v16).

Chaque image passe dans notre OCR ; chaque valeur attendue (JSON) est retrouvée dans les mots lus et
étiquetée (veridoc/datasets/facturesocr.py). Une facture est gardée seulement si toutes ses valeurs sont
retrouvées (une quantité que l'OCR n'a pas lue du tout est tolérée : aucun mot n'est alors mal étiqueté).
Les dossiers train/ et validation/ servent ; test/ reste l'examen (eval_facturesocr.py).

Usage :
    unzip ~/Downloads/facturesocr.zip -d ~/Downloads/facturesocr
    python scripts/make_facturesocr_data.py ~/Downloads/facturesocr      # ≈ 2–5 min sur GPU
Sortie : data/processed/facturesocr_train.jsonl (source « facturesocr »)
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.datasets.facturesocr import label_words, load  # noqa: E402
from veridoc.ocr.pipeline import is_noise, load_models, ocr_image  # noqa: E402
from veridoc.schema import Document, Page, Word, write_jsonl  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="dossier dézippé (avec train/, validation/, test/)")
    ap.add_argument("--ocr-cache", default=None, help="(dev) mots OCR déjà lus, en JSON")
    args = ap.parse_args()
    root = Path(args.folder).expanduser()
    models = None if args.ocr_cache else load_models()

    docs, missing = [], Counter()
    seen = kept = 0
    for split in ("train", "validation"):
        for js in sorted((root / split).glob("*.json")):
            d = load(js)
            if args.ocr_cache:
                c = json.loads((Path(args.ocr_cache) / js.name).read_text())
                words = [Word(t, tuple(b), confidence=k) for t, b, k in c["words"] if not is_noise(t, k)]
                page = Page(1, c["width"], c["height"], words)
            else:
                page = ocr_image(Image.open(js.with_suffix(".jpg")), 1, models)
            labels, miss = label_words([(w.text, w.bbox) for w in page.words], d["gt"])
            seen += 1
            for m in miss:
                missing[m.split("#")[0]] += 1
            if any(not m.startswith("ITEM_QTY") for m in miss):
                continue
            for w, lab in zip(page.words, labels, strict=True):
                w.label = lab
            docs.append(
                Document(
                    id=f"facturesocr-{d['template']}-{js.stem}",
                    source="facturesocr",
                    split="train",
                    pages=[page],
                )
            )
            kept += 1
            if seen % 200 == 0:
                print(f"{seen} images, {kept} gardées", flush=True)
    path = ROOT / "data" / "processed" / "facturesocr_train.jsonl"
    write_jsonl(docs, path)
    print(f"{kept}/{seen} factures gardées -> {path.relative_to(ROOT)}")
    print("valeurs non retrouvées :", dict(missing.most_common()))


if __name__ == "__main__":
    main()
