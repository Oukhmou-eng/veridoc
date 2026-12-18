"""Données d'extraction « vues par l'OCR » (v16) : le modèle d'extraction apprend sur ce que notre OCR lit
vraiment (fautes, mots coupés ou collés, boîtes, ordre de lecture), pas seulement sur le texte propre du PDF.

Pour chaque facture générée : PDF -> image (propre, scan ou photo) -> notre OCR -> chaque mot lu reprend
l'étiquette du vrai mot qu'il recouvre (veridoc/ocr/align.py) -> data/processed/synth-ocr_{train,test}.jsonl

Usage (GPU conseillé, l'OCR tourne dessus) :
    python scripts/make_ocr_extract_data.py --n 3000 --workers 4      # ≈ 20–30 min
"""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.ocr.align import align_labels  # noqa: E402
from veridoc.ocr.pipeline import load_models, ocr_words, words_to_page  # noqa: E402
from veridoc.ocr.render import Segment, augment, render_pdf_page  # noqa: E402
from veridoc.schema import SCALE, Document, write_jsonl  # noqa: E402


def make_images(seed: int):
    """Une facture générée -> [(image abîmée, quads des vrais mots, étiquettes)] + infos du document."""
    from veridoc.synth.invoice_fr import generate_invoice as gen_fr
    from veridoc.synth.invoice_pro import generate_invoice as gen_pro

    rng = random.Random(seed * 13 + 1)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        doc = (gen_pro if rng.random() < 0.8 else gen_fr)(seed, tmp)
        pdf = Path(tmp) / f"{doc.id}.pdf"
        r = rng.random()
        mode = "propre" if r < 0.2 else "scan" if r < 0.65 else "photo"
        for p_idx, page in enumerate(doc.pages):
            img = render_pdf_page(str(pdf), p_idx, rng.uniform(120, 220))
            W, H = img.size
            segs = []
            for w in page.words:  # un « segment » par mot : chaque vrai mot suit la déformation
                x0, y0, x1, y1 = w.bbox
                b = (x0 * W / SCALE, y0 * H / SCALE, x1 * W / SCALE, y1 * H / SCALE)
                segs.append(Segment(w.text, b, [(w.text, b)]))
            if mode != "propre":
                img, segs = augment(img, segs, rng, mode)
            out.append((img, [s.quad for s in segs], [w.label for w in page.words]))
    return {"id": doc.id, "split": doc.split, "mode": mode, "pages": out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--start-seed", type=int, default=700_000)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    models = load_models()
    docs = {"train": [], "test": []}
    kept = total = 0
    t0 = time.time()
    with Pool(args.workers) as pool:
        seeds = range(args.start_seed, args.start_seed + args.n)
        for k, item in enumerate(pool.imap(make_images, seeds, chunksize=4), start=1):
            doc = Document(id=f"{item['id']}-ocr{item['mode']}", source="synthetic-ocr", split=item["split"])
            for p_idx, (img, gold_quads, gold_labels) in enumerate(item["pages"], start=1):
                words, angle = ocr_words(img, models)
                labels = align_labels([q for _, q, _ in words], gold_quads, gold_labels)
                page = words_to_page(words, angle, *img.size, p_idx)
                for w, lab in zip(page.words, labels, strict=True):
                    w.label = lab
                doc.pages.append(page)
                total += sum(lab != "O" for lab in gold_labels)
                kept += sum(lab.startswith("B-") for lab in labels)
            docs["test" if doc.split == "test" else "train"].append(doc)
            if k % 100 == 0:
                print(f"{k}/{args.n} factures ({time.time() - t0:.0f} s)", flush=True)
    for split, ds in docs.items():
        path = ROOT / "data" / "processed" / f"synth-ocr_{split}.jsonl"
        write_jsonl(ds, path)
        print(f"{split}: {len(ds)} factures -> {path.relative_to(ROOT)}")
    print(f"mots étiquetés dans les vraies factures : {total}, débuts de champ retrouvés après OCR : {kept}")


if __name__ == "__main__":
    main()
