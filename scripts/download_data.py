"""Télécharge XFUND (français, GitHub), SROIE, CORD et FUNSD (Hugging Face), au format commun.

Usage :
    python scripts/download_data.py                 # tous les jeux
    python scripts/download_data.py --only xfund-fr --images   # formulaires français + images
    python scripts/download_data.py --only cord     # un seul jeu
    python scripts/download_data.py --limit 20      # 20 documents par split, pour tester vite

Sortie : data/processed/<jeu>_<split>.jsonl et les images dans data/raw/<jeu>/.
Licences : vérifie celle de chaque jeu sur sa page Hugging Face avant toute diffusion.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from veridoc.datasets.cord import convert_cord  # noqa: E402
from veridoc.datasets.hf_bio import convert_funsd, convert_sroie  # noqa: E402
from veridoc.datasets.xfund import convert_xfund  # noqa: E402
from veridoc.schema import write_jsonl  # noqa: E402

XFUND_URL = "https://github.com/doc-analysis/XFUND/releases/download/v1.0"

DATASETS = {
    "xfund-fr": "GitHub doc-analysis/XFUND (français)",
    "sroie": "darentang/sroie",
    "cord": "naver-clova-ix/cord-v2",
    "funsd": "nielsr/funsd",
}


def load(name: str):
    """Charge un jeu. Certains jeux anciens utilisent un script de chargement, que les
    versions récentes de `datasets` refusent : on se rabat alors sur la copie Parquet
    que Hugging Face génère automatiquement (branche refs/convert/parquet)."""
    from datasets import load_dataset

    repo = DATASETS[name]
    try:
        return load_dataset(repo)
    except Exception as first:  # noqa: BLE001
        print(f"[{name}] chargement direct impossible ({first.__class__.__name__}), essai Parquet…")
        return load_dataset(repo, revision="refs/convert/parquet")


def save_image(record: dict, name: str, split: str, idx: int):
    """Sauvegarde l'image si le jeu la fournit ; renvoie (chemin, largeur, hauteur)."""
    img = record.get("image")
    if img is None or not hasattr(img, "save"):
        return record.get("image_path"), None, None
    path = ROOT / "data" / "raw" / name / split / f"{idx}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        img.convert("RGB").save(path)
    return str(path.relative_to(ROOT)), img.width, img.height


def convert_split(name: str, ds_split, split: str, limit: int | None):
    label_names = None
    if name in ("sroie", "funsd"):
        label_names = ds_split.features["ner_tags"].feature.names
    for idx, record in enumerate(ds_split):
        if limit is not None and idx >= limit:
            break
        image_path, w, h = save_image(record, name, split, idx)
        if name == "cord":
            doc = convert_cord(record, split, idx)
            doc.pages[0].image_path = image_path
        else:
            record = {**record, "id": record.get("id", idx), "image_path": image_path}
            # boîtes déjà sur 0–1000 ? alors on ne renormalise pas avec la taille de l'image
            in_pixels = max((max(b) for b in record["bboxes"]), default=0) > 1000
            kw = {"width": w, "height": h} if in_pixels else {}
            convert = convert_sroie if name == "sroie" else convert_funsd
            doc = convert(record, label_names, split, **kw)
        yield doc


def download_xfund(limit: int | None, images: bool) -> None:
    """XFUND français : téléchargé depuis GitHub (pas Hugging Face)."""
    import json
    import urllib.request
    import zipfile

    raw = ROOT / "data" / "raw" / "xfund-fr"
    raw.mkdir(parents=True, exist_ok=True)
    for split, tag in (("train", "train"), ("validation", "val")):
        js = raw / f"fr.{tag}.json"
        if not js.exists():
            urllib.request.urlretrieve(f"{XFUND_URL}/fr.{tag}.json", js)
        image_dir = None
        if images:
            zp = raw / f"fr.{tag}.zip"
            if not zp.exists():
                print(f"[xfund-fr] téléchargement des images {tag} (quelques centaines de Mo)…")
                urllib.request.urlretrieve(f"{XFUND_URL}/fr.{tag}.zip", zp)
                zipfile.ZipFile(zp).extractall(raw / tag)
            image_dir = str((raw / tag).relative_to(ROOT))
        docs = json.loads(js.read_text(encoding="utf-8"))["documents"][:limit]
        out = ROOT / "data" / "processed" / f"xfund-fr_{split}.jsonl"
        n = write_jsonl((convert_xfund(d, split, image_dir) for d in docs), out)
        print(f"[xfund-fr] {split}: {n} documents -> {out.relative_to(ROOT)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=list(DATASETS))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--images", action="store_true", help="XFUND : télécharger aussi les images")
    args = ap.parse_args()

    for name in [args.only] if args.only else DATASETS:
        if name == "xfund-fr":
            download_xfund(args.limit, args.images)
            continue
        ds = load(name)
        for split in ds:
            out = ROOT / "data" / "processed" / f"{name}_{split}.jsonl"
            n = write_jsonl(convert_split(name, ds[split], split, args.limit), out)
            print(f"[{name}] {split}: {n} documents -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
