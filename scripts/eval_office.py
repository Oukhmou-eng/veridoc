"""Phase 3 : le modèle lit-il aussi bien Word et Excel que les PDF ?

Génère N factures en .docx et .xlsx (valeurs connues), les lit avec deux méthodes :
  - directe : positions fabriquées par parsers/docx.py et parsers/xlsx.py ;
  - via PDF : conversion LibreOffice puis parseur PDF (si LibreOffice est installé) ;
puis compare la F1 des champs de facture avec celle des PDF (eval_extraction.py).

Usage :
    python scripts/eval_office.py --n 100
    python scripts/eval_office.py --n 100 --model runs/extract_v7/best.pt
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.extraction.infer import Extractor  # noqa: E402
from veridoc.extraction.metrics import field_scores  # noqa: E402
from veridoc.parsers.docx import parse_docx  # noqa: E402
from veridoc.parsers.office import parse_via_pdf, soffice  # noqa: E402
from veridoc.parsers.xlsx import parse_xlsx  # noqa: E402
from veridoc.synth.office_fr import (  # noqa: E402
    gold_tokens,
    sample_invoice,
    transfer_labels,
    write_docx,
    write_xlsx,
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--start-seed", type=int, default=900_000)  # graines jamais utilisées à l'entraînement
    ap.add_argument("--model", default="runs/extract_v7_pretrained/best.pt")
    ap.add_argument("--keep", action="store_true", help="garder les fichiers générés (runs/office_eval/)")
    args = ap.parse_args()

    ex = Extractor(ROOT / args.model)
    work = ROOT / "runs" / "office_eval" if args.keep else Path(tempfile.mkdtemp(prefix="veridoc-office-"))
    work.mkdir(parents=True, exist_ok=True)
    modes = ["docx direct", "xlsx direct"]
    if soffice():
        modes += ["docx via PDF", "xlsx via PDF"]
    else:
        print("LibreOffice absent : seulement la lecture directe (sudo dnf install libreoffice-writer "
              "libreoffice-calc pour comparer).")
    gold = {m: [] for m in modes}
    pred = {m: [] for m in modes}

    for i, seed in enumerate(range(args.start_seed, args.start_seed + args.n)):
        inv = sample_invoice(seed)
        files = {"docx": work / f"inv{seed}.docx", "xlsx": work / f"inv{seed}.xlsx"}
        segs = {"docx": write_docx(inv, files["docx"]), "xlsx": write_xlsx(inv, files["xlsx"])}
        for mode in modes:
            kind, method = mode.split(" ", 1)
            if method == "direct":
                doc = parse_docx(files[kind]) if kind == "docx" else parse_xlsx(files[kind])
            else:
                doc = parse_via_pdf(files[kind], keep_pdf_dir=work)
            transfer_labels(doc, gold_tokens(segs[kind]))
            labels = ex.label_words(doc)
            for p_idx, page in enumerate(doc.pages):
                gold[mode].append([w.label for w in page.words])
                pred[mode].append(labels[p_idx][0])
        if (i + 1) % 20 == 0:
            print(f"{i + 1}/{args.n} factures…")

    print(f"\nF1 des champs de facture ({args.n} factures, modèle {args.model}) :")
    for mode in modes:
        s = field_scores(gold[mode], pred[mode])
        print(f"\n== {mode} : F1 {s['invoice']['f1']:.4f}")
        for name, v in s["per_field"].items():
            if v["support"]:
                print(f"  {name:<18} F1 {v['f1']:.3f}  (n={v['support']})")
    print("\nÀ comparer avec la F1 « factures générées » de eval_extraction.py (PDF).")
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
