"""Entraîne et calibre les quatre extracteurs v20 à partir de la v19."""

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.extraction.train import train  # noqa: E402

SOURCES = {
    "excel": ["synth-xlsx"],
    "word": ["synth-docx"],
    "ocr": ["synth-ocr", "facturesocr"],
    "pdf": ["synth-pro", "synth-fr"],
}


def config(kind):
    cfg = yaml.safe_load((ROOT / "configs/extract_v19.yaml").read_text())
    files = [f"data/processed/{source}_train.jsonl" for source in SOURCES[kind]]
    if kind == "pdf":
        files.append("data/annotations/real-fr.jsonl")
    return {
        **cfg,
        "name": f"v20/{kind}",
        "init_from": "runs/extract_v19/best.pt",
        "init_keep_head": True,
        "data": files,
        "oversample": {"real-fr": 20} if kind == "pdf" else {},
        "lr": 2e-5,
        "epochs": 2,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=SOURCES)
    args = parser.parse_args()
    jobs = [config(k) for k in ([args.only] if args.only else SOURCES)]
    for cfg in jobs:
        out = ROOT / "runs" / cfg["name"]
        if out.exists():
            parser.error(f"Entraînement déjà présent : {out}")
        for path in [cfg["init_from"], cfg["tokenizer"], *cfg["data"]]:
            if not (ROOT / path).is_file():
                parser.error(f"Fichier manquant : {path}")
    for cfg in jobs:
        train(cfg)
        model = ROOT / "runs" / cfg["name"] / "best.pt"
        subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/calibrate.py"), "--model", str(model)],
            check=True,
        )


if __name__ == "__main__":
    main()
