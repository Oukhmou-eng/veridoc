"""Examen sur de VRAIES mises en page jamais vues à l'entraînement : plusFacteurs.pdf (5 factures).

Les étiquettes sont dans data/exam/plusFacteurs_labels.json (faites à la main, page 3 en anglais exclue).
Tu n'as rien à annoter : il suffit d'avoir le PDF.

Usage :
    python scripts/eval_exam.py ~/Downloads/plusFacteurs.pdf --model runs/extract_v10/best.pt
    python scripts/eval_exam.py ~/Downloads/plusFacteurs.pdf --model runs/extract_v9/best.pt   # comparer

Deux notes :
- F1 « par mot » (comme eval_extraction.py) ;
- « champs justes » : après recollage des morceaux (assemble.py), chaque valeur attendue est-elle trouvée
  avec le bon champ ? C'est la note qui compte pour l'utilisateur.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.extraction.assemble import merge_multiline  # noqa: E402
from veridoc.extraction.infer import ExtractedField, Extractor  # noqa: E402
from veridoc.extraction.metrics import field_scores  # noqa: E402
from veridoc.labels import spans  # noqa: E402
from veridoc.parsers.pdf_digital import parse_pdf  # noqa: E402
from veridoc.schema import Document, write_jsonl  # noqa: E402

LABELS = ROOT / "data" / "exam" / "plusFacteurs_labels.json"


def gold_document(pdf: Path) -> Document:
    """Le PDF relu + les étiquettes du fichier JSON (vérifie que les mots sont bien les mêmes)."""
    spec = json.loads(LABELS.read_text())
    parsed = parse_pdf(pdf)
    doc = Document(id="exam-plusFacteurs", source="exam-fr", split="test")
    for pn, info in spec["pages"].items():
        page = parsed.pages[int(pn) - 1]
        if len(page.words) != info["n_words"]:
            raise SystemExit(
                f"Page {pn} : {len(page.words)} mots lus, {info['n_words']} attendus. "
                "Ce n'est pas le même fichier (ou pas la même version de pdfplumber)."
            )
        for w in page.words:
            w.label = "O"
        for s in info["spans"]:
            words = page.words[s["start"] : s["end"] + 1]
            if " ".join(w.text for w in words) != s["text"]:
                raise SystemExit(f"Page {pn} : « {s['text']} » attendu, mots différents dans le PDF.")
            for k, w in enumerate(words):
                w.label = ("B-" if k == 0 else "I-") + s["field"]
        doc.pages.append(page)
    return doc


def as_fields(page, labels) -> list[ExtractedField]:
    out = []
    for name, a, b in spans(labels):
        ws = page.words[a:b]
        box = (
            min(w.bbox[0] for w in ws),
            min(w.bbox[1] for w in ws),
            max(w.bbox[2] for w in ws),
            max(w.bbox[3] for w in ws),
        )
        out.append(
            ExtractedField(name, " ".join(w.text for w in ws), None, 1.0, page.number, box, list(range(a, b)))
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--model", default="runs/extract_v10/best.pt")
    ap.add_argument("--details", action="store_true", help="afficher chaque champ manqué / en trop")
    args = ap.parse_args()

    doc = gold_document(Path(args.pdf).expanduser())
    write_jsonl([doc], ROOT / "data" / "exam" / "exam-fr.jsonl")  # pour eval_extraction.py aussi
    ex = Extractor(ROOT / args.model)
    pred = ex.label_words(doc)
    gold_l = [[w.label for w in p.words] for p in doc.pages]
    pred_l = [pred[i][0] for i in range(len(doc.pages))]
    s = field_scores(gold_l, pred_l)
    print(f"\nModèle {args.model} — examen plusFacteurs (5 pages)")
    print(f"F1 par mot (champs facture) : {s['invoice']['f1']:.3f}")

    ok, missed, extra = Counter(), Counter(), Counter()
    total = Counter()
    for i, page in enumerate(doc.pages):
        g = {(f.name, f.text) for f in merge_multiline(as_fields(page, gold_l[i]))}
        p = {(f.name, f.text) for f in merge_multiline(as_fields(page, pred_l[i]))}
        for name, text in g:
            total[name] += 1
            if (name, text) in p:
                ok[name] += 1
            else:
                missed[name] += 1
                if args.details:
                    print(f"  p{page.number} MANQUÉ  {name:<16} {text}")
        for name, text in p - g:
            extra[name] += 1
            if args.details:
                print(f"  p{page.number} EN TROP {name:<16} {text}")
    print(f"\n{'Champ':<18} {'justes':>7} {'attendus':>9} {'en trop':>8}")
    for name in sorted(total):
        print(f"{name:<18} {ok[name]:>7} {total[name]:>9} {extra[name]:>8}")
    n_ok, n = sum(ok.values()), sum(total.values())
    print(f"\nChamps justes : {n_ok}/{n} ({n_ok / n:.0%}), champs en trop : {sum(extra.values())}")


if __name__ == "__main__":
    main()
