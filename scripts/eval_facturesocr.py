"""Examen sur le jeu « facturesocr » (images + valeurs attendues) : OCR + extraction, facture par facture.

Usage :
    python scripts/eval_facturesocr.py ~/Downloads/facturesocr/test --model runs/extract_v16/best.pt
    python scripts/eval_facturesocr.py ~/Downloads/facturesocr/test --details      # chaque erreur

Pour chaque facture on compare les VALEURS (pas les positions) : numéro, date, vendeur, client, adresses,
total HT, TVA, total TTC, et chaque ligne d'article (désignation, quantité, prix unitaire, montant).
Résultat par mise en page, et à part pour les mises en page jamais vues à l'entraînement (« seen »: false).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.datasets.facturesocr import gt_to_fields, load, norm_text  # noqa: E402
from veridoc.extraction.assemble import group_items, merge_multiline  # noqa: E402
from veridoc.extraction.infer import Extractor  # noqa: E402
from veridoc.extraction.normalize import normalize_amount  # noqa: E402
from veridoc.ocr.pipeline import is_noise, load_models, ocr_image  # noqa: E402
from veridoc.schema import Document, Page, Word  # noqa: E402

SIMPLE = [
    "INVOICE_NUMBER",
    "DATE",
    "VENDOR_NAME",
    "VENDOR_ADDRESS",
    "CUSTOMER_NAME",
    "CUSTOMER_ADDRESS",
    "SUBTOTAL",
    "TAX",
    "TOTAL",
]


def same(field: str, pred: str | None, want: str) -> bool:
    if pred is None:
        return False
    if field in ("SUBTOTAL", "TAX", "TOTAL", "DATE"):
        return pred == want
    return norm_text(pred) == norm_text(want)


def qty(v) -> str | None:
    if v is None:
        return None
    v = str(v).replace(" (calculée)", "")
    a = normalize_amount(v)
    return a.removesuffix(".00") if a else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="dossier test/ (ou validation/) du zip facturesocr")
    ap.add_argument("--model", default=None, help="défaut : le plus récent de runs/")
    ap.add_argument("--details", action="store_true")
    ap.add_argument("--ocr-cache", default=None, help="(dev) dossier de mots OCR déjà lus, en JSON")
    args = ap.parse_args()

    if args.model is None:
        sys.path.insert(0, str(ROOT / "scripts"))
        from extract import latest_model

        args.model = latest_model()
    print(f"modèle d'extraction : {args.model}")
    ex = Extractor(ROOT / args.model)
    models = None if args.ocr_cache else load_models()

    ok, n = defaultdict(Counter), defaultdict(Counter)
    for js in sorted(Path(args.folder).expanduser().glob("*.json")):
        d = load(js)
        want = gt_to_fields(d["gt"])
        if args.ocr_cache:
            c = json.loads((Path(args.ocr_cache) / js.name).read_text())
            words = [Word(t, tuple(b), confidence=k) for t, b, k in c["words"] if not is_noise(t, k)]
            page = Page(1, c["width"], c["height"], words)
        else:
            page = ocr_image(Image.open(js.with_suffix(".jpg")), 1, models)
        doc = Document(id=js.stem, source="user", split="test", pages=[page])
        fields = merge_multiline(ex.extract(doc))
        best: dict[str, object] = {}
        for f in fields:
            if f.name in SIMPLE and (f.name not in best or f.confidence > best[f.name].confidence):
                best[f.name] = f
        groups = [d["template"], "jamais vues" if d["seen"] is False else "vues", "toutes"]
        for name in SIMPLE:
            f = best.get(name)
            pred = (f.value or f.text) if f else None
            good = same(name, pred, want[name])
            for g in groups:
                ok[g][name] += good
                n[g][name] += 1
            if args.details and not good:
                print(f"  {js.stem} {name:<16} attendu « {want[name]} », lu « {pred} »")
        items = group_items(fields)
        got = {
            (
                norm_text(str(it["desc"]) or "") and tuple(norm_text(str(it["desc"]))),
                qty(it["qty"]),
                normalize_amount(str(it["unit_price"])) if it["unit_price"] else None,
                normalize_amount(str(it["price"])) if it["price"] else None,
            )
            for it in items
        }
        for it in want["items"]:
            key = (tuple(norm_text(it["desc"])), it["qty"], it["unit_price"], it["price"])
            good = key in got
            for g in groups:
                ok[g]["ARTICLE"] += good
                n[g]["ARTICLE"] += 1
            if args.details and not good:
                print(f"  {js.stem} ARTICLE          attendu {key}")

    cols = SIMPLE + ["ARTICLE"]
    short = {
        "INVOICE_NUMBER": "numéro",
        "DATE": "date",
        "VENDOR_NAME": "vendeur",
        "VENDOR_ADDRESS": "adr.vend",
        "CUSTOMER_NAME": "client",
        "CUSTOMER_ADDRESS": "adr.cli",
        "SUBTOTAL": "HT",
        "TAX": "TVA",
        "TOTAL": "TTC",
        "ARTICLE": "articles",
    }
    print("\n" + f"{'':<12}" + "".join(f"{short[c]:>10}" for c in cols) + f"{'total':>10}")
    for g in sorted(n, key=lambda g: (g == "toutes", g in ("vues", "jamais vues"), g)):
        row = "".join(f"{ok[g][c] / max(n[g][c], 1):>10.0%}" for c in cols)
        tot = sum(ok[g].values()) / max(sum(n[g].values()), 1)
        print(f"{g:<12}{row}{tot:>10.1%}")


if __name__ == "__main__":
    main()
