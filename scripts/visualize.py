"""Dessine des documents du format commun avec leurs boîtes colorées par champ.

Usage :
    python scripts/visualize.py data/processed/cord_train.jsonl --n 5
Les images sont écrites dans runs/viz/.
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.schema import read_jsonl  # noqa: E402
from veridoc.viz import draw_page  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "runs" / "viz"))
    args = ap.parse_args()

    docs = list(read_jsonl(args.jsonl))
    random.Random(args.seed).shuffle(docs)
    for doc in docs[: args.n]:
        for page in doc.pages:
            if page.image_path and not Path(page.image_path).is_absolute():
                page.image_path = str(ROOT / page.image_path)
            path = draw_page(page, Path(args.out) / f"{doc.id}_p{page.number}.png")
            fields = ", ".join(f"{f.name}={f.value!r}" for f in doc.fields[:6])
            print(f"{path}  {fields}")


if __name__ == "__main__":
    main()
