"""Statistiques d'un ou plusieurs fichiers JSONL : documents, mots, fréquence des étiquettes.

Usage :
    python scripts/data_stats.py data/processed/*.jsonl
Note bien la part de "O" : elle servira à pondérer la perte en phase 2.
"""

from __future__ import annotations

import argparse
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.schema import read_jsonl  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    args = ap.parse_args()

    for path in args.files:
        counts: Counter[str] = Counter()
        words_per_doc = []
        for doc in read_jsonl(path):
            n = 0
            for page in doc.pages:
                n += len(page.words)
                counts.update(w.label.partition("-")[2] or "O" for w in page.words)
            words_per_doc.append(n)
        total = sum(counts.values()) or 1
        print(f"\n== {path}")
        print(f"documents : {len(words_per_doc)}")
        if words_per_doc:
            print(f"mots par document : médiane {statistics.median(words_per_doc):.0f}, "
                  f"max {max(words_per_doc)}")
        for label, c in counts.most_common():
            print(f"  {label:<16} {c:>8}  {100 * c / total:5.1f} %")


if __name__ == "__main__":
    main()
