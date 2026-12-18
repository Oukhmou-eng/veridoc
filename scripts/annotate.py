"""Outil d'annotation des vraies factures, dans le navigateur.

Usage :
    python scripts/annotate.py ~/factures_reelles/
    puis ouvrir http://127.0.0.1:8765

Au premier lancement, chaque fichier (PDF, .docx, .xlsx) du dossier est lu, ses pages sont rendues en
image, et ton modèle PRÉ-ÉTIQUETTE les mots : tu n'as qu'à corriger. Les documents marqués « Fait » sont
exportés dans data/annotations/real-fr.jsonl (format commun), prêts pour l'entraînement.
Environ 20 % des documents sont mis en « test » automatiquement : ne les change pas après avoir vu les
résultats du modèle dessus.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.annotate.server import serve  # noqa: E402
from veridoc.annotate.store import Store  # noqa: E402
from veridoc.parsers import SUPPORTED, parse_file  # noqa: E402


def safe_stem(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", path.stem)[:80]


def render(path: Path, out_dir: Path, stem: str) -> list[str]:
    if path.suffix.lower() != ".pdf":
        return []
    import pdfplumber

    names = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            name = f"{stem}_p{i}.png"
            page.to_image(resolution=110).original.convert("RGB").save(out_dir / name)
            names.append(name)
    return names


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="dossier contenant tes vraies factures")
    ap.add_argument(
        "--model",
        default="runs/extract_v7_pretrained/best.pt",
        help="modèle pour pré-étiqueter ('none' pour partir de zéro)",
    )
    ap.add_argument("--data", default=str(ROOT / "data" / "annotations"))
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    store = Store(args.data)
    files = sorted(p for p in Path(args.folder).expanduser().iterdir() if p.suffix.lower() in SUPPORTED)
    if not files:
        raise SystemExit(f"Aucun fichier {SUPPORTED} dans {args.folder}")
    extractor = None
    model_path = ROOT / args.model
    if args.model != "none" and model_path.exists():
        from veridoc.extraction.infer import Extractor

        extractor = Extractor(model_path)
        print(f"Pré-étiquetage avec {args.model}")
    for f in files:
        stem = safe_stem(f)
        if store.exists(stem):
            continue
        try:
            doc = parse_file(f)
        except Exception as e:  # noqa: BLE001
            print(f"  ignoré {f.name} : {e}")
            continue
        if sum(len(p.words) for p in doc.pages) == 0:
            print(f"  ignoré {f.name} : aucun mot (PDF scanné ? l'OCR arrive en phase 4)")
            continue
        if extractor is not None:
            for p_idx, (labels, _) in extractor.label_words(doc).items():
                for w, lab in zip(doc.pages[p_idx].words, labels, strict=True):
                    w.label = lab
        store.save_new(stem, doc, render(f, store.images, stem))
        print(f"  ajouté {f.name}")
    print(f"{len(store.list())} documents, {sum(d['done'] for d in store.list())} faits.")
    serve(store, port=args.port)


if __name__ == "__main__":
    main()
