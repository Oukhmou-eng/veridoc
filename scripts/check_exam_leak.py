"""Cherche les pages de l'examen plusFacteurs dans des fichiers JSONL d'entraînement.

    python scripts/check_exam_leak.py data/annotations/real-fr.jsonl
    python scripts/check_exam_leak.py "data/processed/*.jsonl" data/annotations/real-fr.jsonl
"""

from __future__ import annotations

import sys
from glob import glob
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.extraction.data import exam_fingerprints, is_exam_page  # noqa: E402
from veridoc.schema import read_jsonl  # noqa: E402


def main() -> None:
    fps = exam_fingerprints()
    files = sorted({f for a in (sys.argv[1:] or ["data/annotations/real-fr.jsonl"]) for f in glob(a)})
    total = 0
    for f in files:
        for d in read_jsonl(f):
            for p in d.pages:
                if is_exam_page(p, fps):
                    total += 1
                    print(f"{f} : document {d.id} ({d.split}), page {p.number} = page de l'examen")
    print(f"\n{total} page(s) de l'examen trouvée(s) dans {len(files)} fichier(s).")


if __name__ == "__main__":
    main()
