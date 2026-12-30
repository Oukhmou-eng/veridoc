"""Extrait les champs d'un fichier avec ton modèle : PDF, Word (.docx) ou Excel (.xlsx).

Usage :
    python scripts/extract.py facture.pdf
    python scripts/extract.py facture.docx --via-pdf      # Word/Excel convertis par LibreOffice
    python scripts/extract.py facture.pdf --model runs/extract_v7/best.pt
    python scripts/extract.py registre.xlsx                # registre : une ligne = une facture (v12)
Sortie : un tableau dans le terminal, runs/extract_out/<nom>.json et une image par page
(runs/extract_out/<nom>_p1.png) avec les champs trouvés surlignés.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.agents.extractor import extract_fields  # noqa: E402
from veridoc.agents.reader import detect_kind  # noqa: E402
from veridoc.extraction.assemble import group_items, merge_multiline  # noqa: E402
from veridoc.extraction.infer import Extractor  # noqa: E402
from veridoc.extraction.routing import model_label, second_model, select_model  # noqa: E402
from veridoc.parsers import parse_file  # noqa: E402
from veridoc.viz import draw_page  # noqa: E402


def render_pdf_pages(pdf: Path, out_dir: Path, stem: str) -> list[str]:
    """Image de chaque page du PDF, pour dessiner les champs sur le vrai document."""
    import pdfplumber

    paths = []
    with pdfplumber.open(pdf) as doc:
        for i, page in enumerate(doc.pages, start=1):
            path = out_dir / f"{stem}_page{i}.png"
            page.to_image(resolution=110).original.convert("RGB").save(path)
            paths.append(str(path))
    return paths


def show_register(reg, path: Path, out_dir: Path) -> None:
    """Mode registre : colonnes reconnues, une ligne par facture, contrôles, JSON."""
    print(
        f"{path.name} : REGISTRE (une ligne = une facture), feuille « {reg.sheet} », en-tête ligne "
        f"{reg.header_row}, {len(reg.records)} facture(s)\n"
    )
    print("Colonnes reconnues :")
    for letter, c in reg.columns.items():
        if c["champ"]:
            print(f"  {letter:>3}  {c['titre']:<28} -> {c['champ']:<16} (score {c['score']:.2f})")
    others = [c["titre"] for c in reg.columns.values() if not c["champ"]]
    if others:
        print(f"  autres (gardées telles quelles) : {', '.join(others)}")
    print(
        f"\n{'N° facture':<16} {'Date':<11} {'Fournisseur / client':<28} {'HT':>14} {'TVA':>13} "
        f"{'TTC':>14}  Contrôles"
    )
    for rec in reg.records:
        f = rec.fields

        def g(k: str, f: dict = f) -> str:
            return f[k].text if k in f else ""

        who = g("VENDOR_NAME") or g("CUSTOMER_NAME")
        bad = [c for c in rec.checks if not c.endswith("ok")]
        print(
            f"{g('INVOICE_NUMBER'):<16} {g('DATE'):<11} {who[:28]:<28} {g('SUBTOTAL'):>14} {g('TAX'):>13} "
            f"{g('TOTAL'):>14}  {'; '.join(bad) if bad else 'ok'}"
        )
    if reg.totals:
        line = reg.totals.get("_ligne", "?")
        print(f"\nLigne de total (ligne {line}) : TTC = {reg.totals.get('TOTAL', '?')}")
        try:
            s = sum(float(r.fields["TOTAL"].value) for r in reg.records if "TOTAL" in r.fields)
            from veridoc.extraction.normalize import normalize

            t = float(normalize("TOTAL", reg.totals["TOTAL"]))
            verdict = "ok" if abs(s - t) <= 0.05 else "ÉCART"
            s_txt = f"{s:,.2f}".replace(",", " ").replace(".", ",")
            print(f"  somme des factures = {s_txt} -> {verdict}")
        except (KeyError, TypeError, ValueError):
            pass
    payload = {
        "file": str(path),
        "mode": "registre",
        "sheet": reg.sheet,
        "header_row": reg.header_row,
        "columns": reg.columns,
        "records": [r.to_dict() for r in reg.records],
        "totals": reg.totals,
    }
    out = out_dir / f"{path.stem}.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"\n-> {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--model", default="auto", help="auto, v19 ou chemin vers un fichier .pt")
    ap.add_argument("--via-pdf", action="store_true", help="Word/Excel : passer par LibreOffice")
    ap.add_argument("--all-fields", action="store_true", help="inclure KEY / VALUE / HEADER (formulaires)")
    ap.add_argument("--out", default=str(ROOT / "runs" / "extract_out"))
    ap.add_argument("--ocr", action="store_true", help="PDF : OCR des pages même s'il a du texte")
    ap.add_argument("--no-register", action="store_true", help="Excel : ne pas essayer le mode registre")
    args = ap.parse_args()

    path = Path(args.file).expanduser()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".xlsx" and not args.no_register:
        from veridoc.extraction.register import read_register

        reg = read_register(path)
        if reg is not None:
            show_register(reg, path, out_dir)
            return
    doc = parse_file(path, via_pdf=args.via_pdf, ocr=args.ocr)
    n_words = sum(len(p.words) for p in doc.pages)
    ocr_words = [w for p in doc.pages for w in p.words if w.confidence is not None]
    print(
        f"{path.name} : {len(doc.pages)} page(s), {n_words} mots"
        + (f" (lus par OCR, {sum(w.confidence < 0.8 for w in ocr_words)} peu sûrs)" if ocr_words else "")
    )
    if n_words == 0:
        raise SystemExit("Aucun mot trouvé.")

    model = select_model(detect_kind(path, doc), args.model, via_pdf=args.via_pdf)
    print(f"modèle d'extraction : {model}")
    ex = Extractor(model)
    # v9.1 : morceaux d’une même désignation / adresse (coupés par la lecture ligne par ligne) fusionnés
    if args.all_fields:
        fields = merge_multiline(ex.extract(doc, include_generic=True))
    else:
        fields = extract_fields(ex, doc, second_model(model, args.model))

    print(f"\n{'Champ':<18} {'Confiance':>9}  Page  {'Valeur normalisée':<22} Texte")
    for f in sorted(fields, key=lambda f: (f.page, f.bbox[1], f.bbox[0])):
        flag = "  <- à vérifier" if f.confidence < 0.9 or f.value is None or f.review_reason else ""
        where = f" [{', '.join(f.cells)}]" if f.cells else ""
        print(f"{f.name:<18} {f.confidence:>9.3f}  {f.page:>4}  {str(f.value):<22} {f.text}{where}{flag}")

    items = group_items(fields)
    if items:
        print(f"\nLignes d'articles ({len(items)}) :")
        print(f"  {'Qté':>8}  {'PU':>12}  {'Total':>12}  Conf.  Désignation")
        for it in items:
            flag = "  <- à vérifier" if it["confidence"] < 0.9 else ""
            print(
                f"  {str(it['qty']):>8}  {str(it['unit_price']):>12}  {str(it['price']):>12}  "
                f"{it['confidence']:.2f}   {it['desc']}{flag}"
            )

    payload = {"file": str(path), "model": model_label(model),
               "fields": [f.to_dict() for f in fields], "items": items}
    (out_dir / f"{path.stem}.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False))

    # images : on remplace les étiquettes par les prédictions et on dessine
    if path.suffix.lower() == ".pdf":
        images = render_pdf_pages(path, out_dir, path.stem)
    elif ocr_words:
        from PIL import Image, ImageOps

        src = out_dir / f"{path.stem}_source.jpg"  # photo remise droite (rotation EXIF du téléphone)
        ImageOps.exif_transpose(Image.open(path)).convert("RGB").save(src, quality=90)
        images = [str(src)] if len(doc.pages) == 1 else []
    else:
        images = []
    for p_idx, page in enumerate(doc.pages):
        for w in page.words:
            w.label = "O"
        for field in fields:
            if field.page == page.number:
                for offset, idx in enumerate(field.word_ids):
                    page.words[idx].label = ("I-" if offset else "B-") + field.name
        if p_idx < len(images):
            page.image_path = images[p_idx]
        draw_page(page, out_dir / f"{path.stem}_p{page.number}.png")
    print(f"\n-> {out_dir / (path.stem + '.json')} et {out_dir}/{path.stem}_p*.png")


if __name__ == "__main__":
    main()
