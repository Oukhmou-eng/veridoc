"""Interpolation à parts égales d'un spécialiste v20 et de son descendant v21."""

import subprocess
import sys

import torch
from train_specialists import ROOT, SOURCES


def main():
    out = ROOT / "runs/v21_mix"
    out.mkdir(exist_ok=False)
    for kind in SOURCES:
        sources = [ROOT / "runs" / version / kind / "best.pt" for version in ("v20", "v21")]
        a, b = [torch.load(path, map_location="cpu", weights_only=False) for path in sources]
        for key in ("model_config", "labels", "tokenizer"):
            if a[key] != b[key]:
                raise ValueError(f"Incompatibilité : {key}")
        state = {key: torch.lerp(value, b["model"][key], 0.5) for key, value in a["model"].items()}
        path = out / kind / "best.pt"
        path.parent.mkdir()
        torch.save({"model": state, "model_config": a["model_config"], "labels": a["labels"],
                    "tokenizer": a["tokenizer"], "parents": [str(p.relative_to(ROOT)) for p in sources],
                    "weights": [0.5, 0.5]}, path)
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts/calibrate.py"),
                        "--model", str(path)], check=True)


if __name__ == "__main__":
    main()
