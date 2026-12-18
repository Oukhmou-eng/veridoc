"""Entraîne le tokenizer BPE sur les splits train des données traitées.

Usage :
    python scripts/train_tokenizer.py                       # toutes les données data/processed/*.jsonl
    python scripts/train_tokenizer.py --vocab-size 8000
Sortie : runs/tokenizer/tokenizer.json + un rapport (taille du vocabulaire, exemples, couverture).
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.schema import read_jsonl  # noqa: E402
from veridoc.tokenizer.encode import encode_page  # noqa: E402
from veridoc.tokenizer.train import iter_words, train_tokenizer  # noqa: E402

EXAMPLES = ["Facture", "TTC", "SIRET", "Échéance", "1 234,56", "17/01/2026", "Désignation",
            "Montant HT", "FR23150008068", "Antoinenec"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", nargs="*", default=None,
                    help="fichiers JSONL (défaut : data/processed/*.jsonl)")
    ap.add_argument("--vocab-size", type=int, default=16000)
    ap.add_argument("--out", default=str(ROOT / "runs" / "tokenizer" / "tokenizer.json"))
    args = ap.parse_args()

    files = args.data or sorted(str(p) for p in (ROOT / "data" / "processed").glob("*.jsonl"))
    if not files:
        raise SystemExit("Aucun fichier dans data/processed/ : lance d'abord generate_invoices.py.")
    print("Fichiers :", *[Path(f).name for f in files], sep="\n  ")

    tok = train_tokenizer(iter_words(files), vocab_size=args.vocab_size, out_path=args.out)
    print(f"\nVocabulaire : {tok.get_vocab_size()} tokens -> {args.out}")

    print("\nExemples de découpage :")
    for text in EXAMPLES:
        print(f"  {text!r:<18} -> {tok.encode(text).tokens}")

    # longueur des pages en tokens : dit si 512 suffit
    lengths, unk, total = [], 0, 0
    unk_id = tok.token_to_id("[UNK]")
    for f in files:
        for doc in read_jsonl(f):
            for page in doc.pages:
                n = sum(len(tok.encode(w.text).ids) for w in page.words)
                lengths.append(n)
                for w in page.words[:50]:
                    ids = tok.encode(w.text).ids
                    unk += ids.count(unk_id)
                    total += len(ids)
    lengths.sort()
    p95 = lengths[int(0.95 * (len(lengths) - 1))]
    print(f"\nTokens par page : médiane {statistics.median(lengths):.0f}, 95 % < {p95}, max {lengths[-1]}")
    print(f"Pages de plus de 510 tokens (découpées en fenêtres) : {sum(n > 510 for n in lengths)}")
    print(f"Tokens inconnus [UNK] : {100 * unk / max(total, 1):.2f} %")

    # contrôle : une page encodée
    doc = next(read_jsonl(files[0]))
    enc = encode_page(tok, doc.pages[0])
    print(f"\nContrôle sur {doc.id} : {len(enc)} fenêtre(s), "
          f"{sum(enc[0].attention_mask)} tokens réels sur 512")


if __name__ == "__main__":
    main()
