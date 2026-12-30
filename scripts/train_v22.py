"""Ajustement léger des spécialistes v20 : rappel, exemples difficiles et nouveaux gabarits."""

import argparse
import random
import subprocess
import sys
from itertools import islice

from train_specialists import ROOT, SOURCES, config

from veridoc.extraction.data import WindowDataset, drop_exam_pages
from veridoc.extraction.infer import Extractor
from veridoc.extraction.train import is_validation, predict, train
from veridoc.schema import read_jsonl, write_jsonl
from veridoc.synth.layouts import layouts


def difficult(checkpoint, docs):
    """Suréchantillonner les erreurs d'en-tête sans réutiliser les pages de validation."""
    ex = Extractor(checkpoint)
    eligible = [d for d in docs if d.split == "train" and not is_validation(d)]
    for start in range(0, len(eligible), 256):
        subset = eligible[start:start + 256]
        ds = WindowDataset(subset, ex.tok, ex.max_len)
        guesses = predict(ex.model, ds, ex.device, fp16=ex.device.type == "cuda")
        for i, doc in enumerate(subset):
            errors = 0
            for j, page in enumerate(doc.pages):
                for word, label in zip(page.words, guesses[i, j][0], strict=True):
                    if label != word.label and any(
                        key in token for key in ("VENDOR", "CUSTOMER", "DATE", "INVOICE_NUMBER")
                        for token in (label, word.label)
                    ):
                        errors += 1
            if 0 < errors <= 10:
                yield doc


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", choices=SOURCES)
    args = ap.parse_args()
    jobs = [args.only] if args.only else list(SOURCES)
    base = ROOT / "runs/v22"
    if any((base / k).exists() for k in jobs):
        ap.error("Cette version existe déjà.")
    for kind in jobs:
        parent = f"runs/v20/{kind}/best.pt"
        cfg = config(kind)
        docs = []
        for source in SOURCES[kind]:
            path = ROOT / f"data/processed/{source}_train.jsonl"
            docs.extend(islice(read_jsonl(path), 3600))
        docs, _ = drop_exam_pages([d for d in docs if d.split == "train"])
        hard = list(difficult(ROOT / parent, docs))
        random.Random(22).shuffle(hard)
        extra = min(len(hard), len(docs) // 10)
        new = min(900, len(docs) // 5)
        print(f"{kind}: {len(docs)} documents, {extra} difficiles répétés, {new} variantes.")
        path = base / f"{kind}.jsonl"
        write_jsonl(docs + hard[:extra] + list(layouts(new, seed=42000)), path)
        del docs, hard
        cfg.update(name=f"v22/{kind}", init_from=parent, data=[str(path.relative_to(ROOT))],
                   lr=1.0e-5, epochs=2, oversample={})
        train(cfg)
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts/calibrate.py"),
                        "--model", str(base / kind / "best.pt")], check=True)


if __name__ == "__main__":
    main()
