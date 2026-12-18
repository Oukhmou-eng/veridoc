"""Prépare les données de l'OCR à partir de factures générées (jamais de l'examen).

Pour chaque facture : PDF -> image à une résolution au hasard -> 2 versions abîmées (« scan » et
« photo ») -> segments découpés pour le lecteur + page réduite pour le détecteur.

Usage :
    python scripts/make_ocr_data.py --n 4000 --workers 6        # ≈ 30–60 min selon le processeur
Sortie : data/ocr/rec_<split>_<k>.npz (lecteur), data/ocr/det_<split>/*.jpg + *.json (détecteur)
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.ocr.data import crop_segment, det_input  # noqa: E402
from veridoc.ocr.render import augment, render_pdf_page, segments  # noqa: E402

OUT = ROOT / "data" / "ocr"


def job(args: tuple[int, int, int]) -> dict:
    """Factures [start, start+count) -> un shard par split. Renvoie des statistiques."""
    start, count, shard = args
    from veridoc.synth.invoice_fr import generate_invoice as gen_fr
    from veridoc.synth.invoice_pro import generate_invoice as gen_pro

    crops = {"train": ([], []), "test": ([], [])}
    n_pages = 0
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(start, start + count):
            rng = random.Random(seed * 7 + 3)
            doc = (gen_pro if rng.random() < 0.8 else gen_fr)(seed, tmp)
            pdf = Path(tmp) / f"{doc.id}.pdf"
            split = "test" if doc.split == "test" else "train"
            for p_idx, page in enumerate(doc.pages):
                img = render_pdf_page(str(pdf), p_idx, rng.uniform(110, 220))
                segs = segments(page, *img.size)
                for mode in ("scan", "photo"):
                    im, ss = augment(img, segs, rng, mode)
                    for s in ss:
                        a = crop_segment(im, s.quad, rng)
                        if a is not None and s.text.strip():
                            crops[split][0].append(a)
                            crops[split][1].append(s.text)
                    small, k = det_input(im)
                    name = f"{doc.id}_p{p_idx + 1}_{mode}"
                    d = OUT / f"det_{split}"
                    from PIL import Image

                    Image.fromarray(small).save(d / f"{name}.jpg", quality=90)
                    boxes = [[round(c * k, 1) for c in s.box] for s in ss]
                    quads = [[[round(x * k, 1), round(y * k, 1)] for x, y in s.quad] for s in ss]
                    (d / f"{name}.json").write_text(json.dumps({"boxes": boxes, "quads": quads}))
                    n_pages += 1
            pdf.unlink(missing_ok=True)
    stats = {"pages": n_pages}
    for split, (arrs, texts) in crops.items():
        if not arrs:
            continue
        base = OUT / f"rec_{split}_{shard:03d}"
        np.save(f"{base}.npy", np.concatenate([a.ravel() for a in arrs]))  # pixels (lu sans tout charger)
        np.savez(
            f"{base}.npz", widths=np.array([a.shape[1] for a in arrs], dtype=np.int32), texts=np.array(texts)
        )
        stats[split] = len(arrs)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=4000)
    ap.add_argument("--start-seed", type=int, default=500_000)  # autres graines que les jeux d'extraction
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--per-shard", type=int, default=100)
    args = ap.parse_args()
    for split in ("train", "test"):
        (OUT / f"det_{split}").mkdir(parents=True, exist_ok=True)
    jobs = [
        (s, min(args.per_shard, args.start_seed + args.n - s), k)
        for k, s in enumerate(range(args.start_seed, args.start_seed + args.n, args.per_shard))
    ]
    total = {"pages": 0, "train": 0, "test": 0}
    with Pool(args.workers) as pool:
        for i, st in enumerate(pool.imap_unordered(job, jobs), start=1):
            for k, v in st.items():
                total[k] = total.get(k, 0) + v
            print(
                f"{i}/{len(jobs)} lots — {total['pages']} pages, {total['train']} segments train, "
                f"{total['test']} test",
                flush=True,
            )
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
