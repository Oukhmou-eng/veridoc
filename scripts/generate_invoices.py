"""Génère des factures synthétiques (PDF + annotations au format commun).

Usage :
    python scripts/generate_invoices.py --kind pro --n 20       # essai : factures réalistes (Maroc + France)
    python scripts/generate_invoices.py --kind pro --n 15000    # jeu d'entraînement v9
    python scripts/generate_invoices.py --kind fr --n 10000     # ancien générateur (v1–v8)
    python scripts/generate_invoices.py --kind xlsx --n 8000 --no-pdf   # factures Excel (v11)
    python scripts/generate_invoices.py --kind docx --n 8000 --no-pdf   # factures Word (v13)
Sortie : data/synthetic/invoices_<kind>/*.pdf (ou .xlsx) et data/processed/synth-<kind>_{train,test}.jsonl
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.schema import write_jsonl  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["pro", "fr", "xlsx", "docx"], default="pro")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--start-seed", type=int, default=0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-pdf", action="store_true", help="supprimer PDF / XLSX après lecture")
    args = ap.parse_args()
    if args.kind == "pro":
        from veridoc.synth.invoice_pro import generate_invoice
    elif args.kind == "docx":
        from veridoc.synth.docx_pro import generate_docx_invoice as generate_invoice
    elif args.kind == "xlsx":
        from veridoc.synth.xlsx_pro import generate_xlsx_invoice as generate_invoice
    else:
        from veridoc.synth.invoice_fr import generate_invoice
    out = Path(args.out or ROOT / "data" / "synthetic" / f"invoices_{args.kind}")

    by_split: dict[str, list] = {"train": [], "test": []}
    profiles: Counter = Counter()
    for seed in range(args.start_seed, args.start_seed + args.n):
        doc = generate_invoice(seed, out)
        by_split[doc.split].append(doc)
        profiles[getattr(doc, "stats", {}).get("profile", "FR")] += 1
        if args.no_pdf:
            (out / f"{doc.id}.pdf").unlink(missing_ok=True)
            (out / f"{doc.id}.xlsx").unlink(missing_ok=True)
            (out / f"{doc.id}.docx").unlink(missing_ok=True)
        if (seed + 1 - args.start_seed) % 500 == 0:
            print(f"{seed + 1 - args.start_seed} factures…")
    for split, docs in by_split.items():
        path = ROOT / "data" / "processed" / f"synth-{args.kind}_{split}.jsonl"
        write_jsonl(docs, path)
        templates = Counter(d.id.split("-")[2] for d in docs)
        print(f"{split}: {len(docs)} factures, {len(templates)} gabarits -> {path.relative_to(ROOT)}")
    if args.kind == "pro":
        print("profils :", dict(profiles))


if __name__ == "__main__":
    main()
