"""Examen Excel : 4 factures .xlsx faites à la main (veridoc/exam/excel_exam.py), jamais vues à
l'entraînement. Les fichiers sont recréés dans data/exam/excel/ (tu peux les ouvrir dans LibreOffice).

Usage :
    python scripts/eval_excel_exam.py --model runs/extract_v11/best.pt
    python scripts/eval_excel_exam.py --model runs/extract_v11/best.pt --details
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_exam import as_fields  # noqa: E402

from veridoc.exam.excel_exam import build_exam  # noqa: E402
from veridoc.extraction.assemble import merge_multiline  # noqa: E402
from veridoc.extraction.infer import Extractor  # noqa: E402
from veridoc.extraction.metrics import field_scores  # noqa: E402
from veridoc.schema import write_jsonl  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="runs/extract_v11/best.pt")
    ap.add_argument("--details", action="store_true", help="afficher chaque champ manqué / en trop")
    args = ap.parse_args()

    docs = build_exam(ROOT / "data" / "exam" / "excel")
    write_jsonl(docs, ROOT / "data" / "exam" / "exam-xlsx.jsonl")
    ex = Extractor(ROOT / args.model)
    gold_all, pred_all = [], []
    ok, total, extra = Counter(), Counter(), Counter()
    for doc in docs:
        pred = ex.label_words(doc)
        for i, page in enumerate(doc.pages):
            gl, pl = [w.label for w in page.words], pred[i][0]
            gold_all.append(gl)
            pred_all.append(pl)
            g = {(f.name, f.text) for f in merge_multiline(as_fields(page, gl))}
            p = {(f.name, f.text) for f in merge_multiline(as_fields(page, pl))}
            name_doc = doc.id.removeprefix("exam-xlsx-")
            for name, text in sorted(g):
                total[name] += 1
                if (name, text) in p:
                    ok[name] += 1
                elif args.details:
                    print(f"  {name_doc:<14} MANQUÉ  {name:<16} {text}")
            for name, text in sorted(p - g):
                extra[name] += 1
                if args.details:
                    print(f"  {name_doc:<14} EN TROP {name:<16} {text}")
    s = field_scores(gold_all, pred_all)
    print(f"\nModèle {args.model} — examen Excel (4 factures)")
    print(f"F1 par mot (champs facture) : {s['invoice']['f1']:.3f}")
    print(f"\n{'Champ':<18} {'justes':>7} {'attendus':>9} {'en trop':>8}")
    for name in sorted(total):
        print(f"{name:<18} {ok[name]:>7} {total[name]:>9} {extra[name]:>8}")
    n_ok, n = sum(ok.values()), sum(total.values())
    print(f"\nChamps justes : {n_ok}/{n} ({n_ok / n:.0%}), champs en trop : {sum(extra.values())}")


if __name__ == "__main__":
    main()
