"""Examen OCR : plusFacteurs.pdf transformé en images (scan propre, scan abîmé, photo), puis OCR + extraction.

On compare aux mêmes étiquettes que eval_exam.py (le PDF numérique) : on voit ce que l'OCR fait perdre.

Usage :
    python scripts/eval_ocr_exam.py ~/Downloads/plusFacteurs.pdf --model runs/extract_v13/best.pt
    python scripts/eval_ocr_exam.py ~/Downloads/plusFacteurs.pdf --modes photo --details --save runs/ocr_exam

Deux notes par mode :
- « mots lus justes » : part des mots du PDF retrouvés à l'identique par l'OCR ;
- « champs justes » : comme eval_exam.py (champ + texte exact, après recollage).
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_exam import as_fields, gold_document  # noqa: E402

from veridoc.extraction.assemble import merge_multiline  # noqa: E402
from veridoc.extraction.infer import Extractor  # noqa: E402
from veridoc.ocr.charset import clean  # noqa: E402
from veridoc.ocr.detect import iou, match_boxes  # noqa: E402
from veridoc.ocr.geometry import quad_box  # noqa: E402
from veridoc.ocr.pipeline import detect, load_models, ocr_image, read_segments  # noqa: E402
from veridoc.ocr.render import augment, render_pdf_page, segments  # noqa: E402
from veridoc.ocr.train_rec import edit_distance  # noqa: E402
from veridoc.schema import Document  # noqa: E402


def page_image(pdf: Path, gold_page, mode: str):
    """-> (image, quads vrais des segments). Toujours la même image pour une page et un mode."""
    rng = random.Random(1000 + gold_page.number)
    img = render_pdf_page(str(pdf), gold_page.number - 1, 200 if mode == "propre" else rng.uniform(150, 200))
    segs = segments(gold_page, *img.size)
    if mode != "propre":
        img, segs = augment(img, segs, rng, "scan" if mode == "scan" else "photo")
    return img, [s.quad for s in segs]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--model", default="runs/extract_v13/best.pt")
    ap.add_argument("--det", default=None, help="poids du détecteur (défaut runs/ocr_det/best.pt)")
    ap.add_argument("--rec", default=None, help="poids du lecteur (défaut runs/ocr_rec/best.pt)")
    ap.add_argument("--modes", default="propre,scan,photo")
    ap.add_argument("--details", action="store_true")
    ap.add_argument("--diag", action="store_true", help="séparer les erreurs du détecteur et du lecteur")
    ap.add_argument("--save", default=None, help="dossier où garder les images et les mots lus")
    args = ap.parse_args()

    pdf = Path(args.pdf).expanduser()
    gold = gold_document(pdf)
    ex = Extractor(ROOT / args.model)
    models = load_models(args.det, args.rec)
    save = Path(args.save) if args.save else None
    if save:
        save.mkdir(parents=True, exist_ok=True)

    summary = []
    errors: list[str] = []
    for mode in args.modes.split(","):
        doc = Document(id=f"ocr-{mode}", source="exam-fr", split="test")
        diag = Counter()
        for gp in gold.pages:
            img, gold_quads = page_image(pdf, gp, mode)
            page = ocr_image(img, gp.number, models)
            if args.diag:
                det, rec, dev = models
                pred_quads, _ = detect(img.convert("L"), det, dev)
                gb = [quad_box(q) for q in gold_quads]
                diag["found"] += match_boxes([quad_box(q) for q in pred_quads], gb)
                diag["gold"] += len(gb)
                diag["pred"] += len(pred_quads)
                # lecteur : chaque segment détecté qui recouvre un vrai segment est comparé à son texte.
                # (Les boîtes du PDF de l'examen sont décalées vers le bas à cause de ses polices : on ne
                # les donne pas au lecteur, on se sert seulement du texte.)
                read = read_segments(img.convert("L"), pred_quads, rec, dev)
                texts = [s.text for s in segments(gp, *img.size)]
                for q, seg in zip(pred_quads, read, strict=True):
                    b = quad_box(q)
                    best = max(range(len(gb)), key=lambda i: iou(b, gb[i]), default=None)
                    if best is None or iou(b, gb[best]) < 0.5:
                        continue
                    got = " ".join(t for t, _, _ in seg)
                    want = clean(texts[best])
                    diag["seg_n"] += 1
                    diag["seg_ok"] += got == want
                    diag["err"] += edit_distance(got, want)
                    diag["chars"] += max(len(want), 1)
                    if got != want:
                        errors.append(f"{mode}\tp{gp.number}\t{want}\t{got}")
            doc.pages.append(page)
            if save:
                img.save(save / f"{mode}_p{gp.number}.jpg", quality=85)
                (save / f"{mode}_p{gp.number}.txt").write_text(" ".join(w.text for w in page.words))

        g_words = Counter(clean(w.text) for p in gold.pages for w in p.words)
        o_words = Counter(w.text for p in doc.pages for w in p.words)
        word_ok = sum((g_words & o_words).values()) / max(sum(g_words.values()), 1)
        if args.diag:
            print(
                f"[diag {mode}] détecteur : {diag['found']}/{diag['gold']} segments retrouvés "
                f"({diag['pred']} trouvés au total) ; lecteur : {diag['seg_ok']}/{diag['seg_n']} "
                f"segments lus à l'identique, CER {diag['err'] / max(diag['chars'], 1):.1%}"
            )
        pred = ex.label_words(doc)
        ok = n = extra = 0
        print(
            f"\n=== {mode} : {sum(len(p.words) for p in doc.pages)} mots lus "
            f"({sum(g_words.values())} dans le PDF), mots lus justes {word_ok:.1%}"
        )
        for i, (gp, op) in enumerate(zip(gold.pages, doc.pages, strict=True)):
            g = {(f.name, clean(f.text)) for f in merge_multiline(as_fields(gp, [w.label for w in gp.words]))}
            p = {(f.name, clean(f.text)) for f in merge_multiline(as_fields(op, pred[i][0]))}
            n += len(g)
            ok += len(g & p)
            extra += len(p - g)
            if args.details:
                for name, text in sorted(g - p):
                    print(f"  p{gp.number} MANQUÉ  {name:<16} {text}")
                for name, text in sorted(p - g):
                    print(f"  p{gp.number} EN TROP {name:<16} {text}")
        print(f"champs justes : {ok}/{n}, en trop : {extra}")
        summary.append((mode, word_ok, ok, n, extra))

    if args.diag:
        out = ROOT / "runs" / "ocr_exam_erreurs.tsv"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("mode\tpage\tattendu\tlu\n" + "\n".join(errors) + "\n")
        print(f"\nErreurs du lecteur ({len(errors)}) -> {out}")
    print(f"\n{'Mode':<8} {'mots justes':>12} {'champs justes':>14} {'en trop':>8}")
    for mode, wo, ok, n, extra in summary:
        print(f"{mode:<8} {wo:>12.1%} {f'{ok}/{n}':>14} {extra:>8}")


if __name__ == "__main__":
    main()
