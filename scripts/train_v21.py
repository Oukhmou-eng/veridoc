"""Spécialisation sur des factures à blocs et tableaux variables, avec rappel des données v20."""

import argparse
import subprocess
import sys
from itertools import islice

from train_specialists import ROOT, SOURCES, config

from veridoc.extraction.train import train
from veridoc.schema import read_jsonl, write_jsonl
from veridoc.synth.layouts import layouts


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", choices=SOURCES)
    args = ap.parse_args()
    base = ROOT / "runs/v21"
    jobs = [args.only] if args.only else list(SOURCES)
    if any((base / kind).exists() for kind in jobs):
        ap.error("Dossier v21 déjà présent pour au moins un modèle demandé.")
    layout_file = base / "layouts.jsonl"
    if not layout_file.exists():
        write_jsonl(layouts(2400), layout_file)
    for kind in jobs:
        cfg = config(kind)
        replay = base / f"replay-{kind}.jsonl"
        # Le partage par gabarit des données de rappel reste celui de la v20.
        write_jsonl((doc for source in SOURCES[kind]
                     for doc in islice(read_jsonl(ROOT / f"data/processed/{source}_train.jsonl"), 2400)
                     if doc.split == "train"), replay)
        cfg.update(name=f"v21/{kind}", init_from=f"runs/v20/{kind}/best.pt",
                   data=[str(p.relative_to(ROOT)) for p in (layout_file, replay)],
                   lr=3e-5, epochs=2, oversample={})
        train(cfg)
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts/calibrate.py"),
                        "--model", str(base / kind / "best.pt")], check=True)


if __name__ == "__main__":
    main()
