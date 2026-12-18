"""Évalue un modèle entraîné sur les jeux de TEST (jamais vus pendant l'entraînement).

Usage :
    python scripts/eval_extraction.py runs/extract_small/best.pt
Par défaut : test synthétique (gabarits jamais vus) et XFUND-fr validation (vrais formulaires).
À ne lancer qu'à la fin d'une série d'essais : regarder le test pour régler le modèle serait tricher.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.extraction.data import WindowDataset, load_docs  # noqa: E402
from veridoc.extraction.model import LayoutTransformer, ModelConfig  # noqa: E402
from veridoc.extraction.train import evaluate  # noqa: E402
from veridoc.tokenizer.encode import load_tokenizer  # noqa: E402

DEFAULT_SETS = [("data/processed/synth-fr_test.jsonl", "test"),
                ("data/processed/synth-pro_test.jsonl", "test"),
                ("data/annotations/real-fr.jsonl", "test"),
                ("data/exam/exam-fr.jsonl", "test"),
                ("data/processed/xfund-fr_validation.jsonl", "validation")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint")
    ap.add_argument("--set", nargs=2, action="append", metavar=("JSONL", "SPLIT"),
                    help="jeu à évaluer (répétable). Défaut : test synthétique + XFUND-fr")
    args = ap.parse_args()

    ckpt = torch.load(args.checkpoint, map_location="cpu", weights_only=False)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = LayoutTransformer(ModelConfig(**ckpt["model_config"]))
    model.load_state_dict(ckpt["model"])
    model.to(device)
    tok = load_tokenizer(ROOT / ckpt["tokenizer"])
    max_len = ckpt["model_config"]["max_len"]

    results = {}
    for path, split in args.set or DEFAULT_SETS:
        if not (ROOT / path).exists():
            print(f"(absent, ignoré) {path}")
            continue
        ds = WindowDataset(load_docs([ROOT / path], split), tok, max_len)
        scores = evaluate(model, ds, device, fp16=device.type == "cuda")
        results[path] = scores
        m, inv = scores["micro"], scores["invoice"]
        print(f"\n== {path} ({len(ds.docs)} documents) : F1 tous champs {m['f1']:.4f}"
              + (f", F1 champs de facture {inv['f1']:.4f}" if inv["support"] else ""))
        for name, s in scores["per_field"].items():
            print(f"  {name:<18} F1 {s['f1']:.3f}  (n={s['support']})")
    out = Path(args.checkpoint).with_name("test_metrics.json")
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False))
    print(f"\n-> {out}")


if __name__ == "__main__":
    main()
