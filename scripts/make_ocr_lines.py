"""Lignes synthétiques en beaucoup de polices pour le lecteur OCR (v15). À lancer APRÈS make_ocr_data.py
(les textes des vraies factures générées servent de vocabulaire) et get_fonts.py (les polices).

Usage :
    python scripts/get_fonts.py
    python scripts/make_ocr_lines.py --n 400000 --workers 6      # ≈ 10 min, ≈ 2,5 Go
Sortie : data/ocr/rec_train_lines_<k>.npy/.npz, lus avec les autres par train_rec.
"""

from __future__ import annotations

import argparse
import random
import sys
from glob import glob
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.ocr.lines import fonts_or_die, make_line  # noqa: E402

OUT = ROOT / "data" / "ocr"
_STATE: dict = {}


def _init(corpus: list[str]) -> None:
    _STATE["fonts"] = fonts_or_die()
    _STATE["corpus"] = corpus


def job(args: tuple[int, int, int]) -> int:
    seed, count, shard = args
    rng = random.Random(seed)
    arrs, texts = [], []
    while len(arrs) < count:
        r = make_line(rng, _STATE["fonts"], _STATE["corpus"])
        if r is not None:
            arrs.append(r[0])
            texts.append(r[1])
    base = OUT / f"rec_train_lines_{shard:03d}"
    np.save(f"{base}.npy", np.concatenate([a.ravel() for a in arrs]))
    np.savez(
        f"{base}.npz", widths=np.array([a.shape[1] for a in arrs], dtype=np.int32), texts=np.array(texts)
    )
    return count


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=400_000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--per-shard", type=int, default=20_000)
    args = ap.parse_args()
    corpus = []
    for f in sorted(glob(str(OUT / "rec_train_[0-9]*.npz"))):
        corpus += [str(t) for t in np.load(f)["texts"]]
    corpus = sorted(set(corpus))
    print(f"{len(corpus)} textes de factures générées comme vocabulaire")
    if not corpus:
        print("(aucun : lance d'abord make_ocr_data.py pour de meilleurs textes)")
    fonts = fonts_or_die()
    print(f"{len(fonts)} polices")
    jobs = [
        (900_000 + k, min(args.per_shard, args.n - s), k)
        for k, s in enumerate(range(0, args.n, args.per_shard))
    ]
    done = 0
    with Pool(args.workers, initializer=_init, initargs=(corpus,)) as pool:
        for i, c in enumerate(pool.imap_unordered(job, jobs), start=1):
            done += c
            print(f"{i}/{len(jobs)} lots — {done} lignes", flush=True)
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
