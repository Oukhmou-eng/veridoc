"""Calibre la température d'un checkpoint d'extraction et sauvegarde calibration.json.

Méthode (corrige deux défauts de la première version) :
- T est ajustée sur des données **disjointes** de celles qui mesurent l'ECE : chaque source est
  partagée 50/50 par hachage de l'identifiant (fit / eval), donc l'ECE « après » n'est plus
  optimiste par construction ;
- le fit mélange du synthétique (mises en page jamais vues) et de vrais formulaires français
  (`xfund-fr_validation`, jamais utilisés pour l'entraînement). `facturesocr` n'est PAS dans le fit
  (c'est un jeu d'entraînement) : il n'est affiché qu'à titre de diagnostic, clairement marqué.

Les pages de l'examen plusFacteurs sont retirées de tout document chargé (règle d'or).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import torch
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from veridoc.calibration.split import split_fit_eval  # noqa: E402
from veridoc.calibration.temperature import compute_ece, fit_temperature, save_calibration  # noqa: E402
from veridoc.extraction.data import WindowDataset, exam_fingerprints, is_exam_page  # noqa: E402
from veridoc.extraction.model import LayoutTransformer, ModelConfig  # noqa: E402
from veridoc.schema import Document  # noqa: E402
from veridoc.tokenizer import load_tokenizer  # noqa: E402

SYNTH_TEST_FILES = [
    ROOT / "data/processed/synth-pro_test.jsonl",
    ROOT / "data/processed/synth-fr_test.jsonl",
    ROOT / "data/processed/synth-docx_test.jsonl",
    ROOT / "data/processed/synth-xlsx_test.jsonl",
    ROOT / "data/processed/synth-ocr_test.jsonl",
]
REAL_VALIDATION_FILE = ROOT / "data/processed/xfund-fr_validation.jsonl"
DIAG_FILE = ROOT / "data/processed/facturesocr_train.jsonl"  # vu à l'entraînement -> diagnostic seulement


def load_docs(paths: list[Path], max_per_file: int, fps: list[list[str]]) -> tuple[list[Document], int]:
    """Charge au plus `max_per_file` documents par fichier ; retire toute page de l'examen."""
    docs: list[Document] = []
    removed = 0
    for p in paths:
        if not p.exists():
            continue
        count = 0
        with p.open(encoding="utf-8") as f:
            for line in f:
                if count >= max_per_file:
                    break
                count += 1
                d = Document.from_dict(json.loads(line))
                if fps:
                    keep = [pg for pg in d.pages if not is_exam_page(pg, fps)]
                    removed += len(d.pages) - len(keep)
                    if not keep:
                        continue
                    d.pages = keep
                docs.append(d)
    return docs, removed


def collect_logits(
    model: torch.nn.Module, tok, docs: list[Document], device: torch.device, max_len: int, batch_size: int
) -> tuple[torch.Tensor | None, torch.Tensor | None]:
    """Passe le modèle sur les documents et renvoie (logits (N, C) filtrés sur labels != -100, labels)."""
    if not docs:
        return None, None
    ds = WindowDataset(docs, tok, max_len)
    loader = DataLoader(ds, batch_size=batch_size, shuffle=False)
    all_logits, all_labels = [], []
    with torch.no_grad():
        for batch in loader:
            labels = batch.pop("labels").to(device)
            batch.pop("index", None)  # WindowDataset renvoie aussi l'index, que le modèle ne prend pas
            batch = {k: v.to(device) for k, v in batch.items()}
            with torch.autocast("cuda", dtype=torch.float16, enabled=device.type == "cuda"):
                logits = model(**batch)
            mask = labels != -100
            if mask.any():
                all_logits.append(logits[mask].float().cpu())
                all_labels.append(labels[mask].cpu())
    if not all_logits:
        return None, None
    return torch.cat(all_logits, dim=0), torch.cat(all_labels, dim=0)


def ece_pair(logits: torch.Tensor, labels: torch.Tensor, temp: float) -> dict:
    return {
        "n_tokens": int(labels.numel()),
        "ece_before": round(compute_ece(logits, labels), 6),
        "ece_after": round(compute_ece(logits / temp, labels), 6),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="Chemin vers best.pt (ex. runs/extract_v19/best.pt)")
    ap.add_argument("--max-per-file", type=int, default=150,
                    help="Nombre max de documents par fichier et par source")
    ap.add_argument("--batch-size", type=int, default=8)
    args = ap.parse_args()

    ckpt_path = ROOT / args.model
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    model = LayoutTransformer(ModelConfig(**ckpt["model_config"]))
    model.load_state_dict(ckpt["model"])
    model.to(device).eval()

    tok_path = Path(ckpt["tokenizer"])
    tok = load_tokenizer(tok_path if tok_path.is_absolute() else ROOT / tok_path)
    max_len = ckpt["model_config"]["max_len"]
    fps = exam_fingerprints()

    # --- Chargement : rien de ce qui a servi à entraîner le modèle, et jamais l'examen ---
    synth_docs, r_synth = load_docs(SYNTH_TEST_FILES, args.max_per_file, fps)
    real_docs, r_real = load_docs([REAL_VALIDATION_FILE], args.max_per_file, fps)
    diag_docs, r_diag = load_docs([DIAG_FILE], args.max_per_file, fps)
    print(f"Documents chargés : synth-test={len(synth_docs)}, xfund-validation={len(real_docs)}, "
          f"diagnostic facturesocr={len(diag_docs)}")
    if r_synth + r_real + r_diag:
        print(f"Pages de l'examen retirées : {r_synth + r_real + r_diag} (règle d'or)")

    # --- Partage disjoint fit / eval ---
    s_fit, s_eval = split_fit_eval(synth_docs)
    r_fit, r_eval = split_fit_eval(real_docs)
    fit_docs = s_fit + r_fit
    eval_groups = {"synth-test": s_eval, "xfund-validation": r_eval}
    if not fit_docs:
        raise SystemExit("Aucun document dans le fit : impossible d'ajuster la température.")
    print(f"Partage fit/eval (sha256 de l'id, disjoint) : "
          f"fit={len(fit_docs)} docs, eval={sum(len(v) for v in eval_groups.values())} docs")

    fit_parts: dict[str, tuple[torch.Tensor, torch.Tensor]] = {}
    fit_by_source = {"synth-test": s_fit, "xfund-validation": r_fit}
    for name, docs in fit_by_source.items():
        logits, labels = collect_logits(model, tok, docs, device, max_len, args.batch_size)
        if logits is not None and labels is not None:
            fit_parts[name] = (logits, labels)

    all_fit_L = torch.cat([p[0] for p in fit_parts.values()], dim=0)
    all_fit_Y = torch.cat([p[1] for p in fit_parts.values()], dim=0)
    temp = fit_temperature(all_fit_L, all_fit_Y)

    # Températures par domaine : le synthétique est sous-confiant (T < 1) tandis que les vrais
    # formulaires peuvent l'être dans l'autre sens ; une seule T mélangée ne satisfait pas les deux.
    temps_dom = {name: fit_temperature(L, Y) for name, (L, Y) in fit_parts.items() if Y.numel() >= 200}

    # --- ECE mesurée sur eval uniquement (jamais utilisée pour ajuster T) ---
    eval_json: dict = {"note": "disjoint du fit ; jamais vu à l'entraînement"}
    all_logits, all_labels = [], []
    for name, docs in eval_groups.items():
        logits, labels = collect_logits(model, tok, docs, device, max_len, args.batch_size)
        if logits is None or labels is None:
            continue
        res = ece_pair(logits, labels, temp)
        res["n_docs"] = len(docs)
        if name in temps_dom:
            res["temp_domaine"] = round(temps_dom[name], 6)
            res["ece_after_temp_domaine"] = round(
                compute_ece(logits / temps_dom[name], labels), 6
            )
        eval_json[name] = res
        all_logits.append(logits)
        all_labels.append(labels)

    if not all_logits:
        raise SystemExit("Aucun document dans l'eval : impossible de mesurer l'ECE.")
    all_L, all_Y = torch.cat(all_logits, dim=0), torch.cat(all_labels, dim=0)
    all_res = ece_pair(all_L, all_Y, temp)
    all_res["n_docs"] = sum(len(v) for v in eval_groups.values())
    eval_json["all"] = all_res

    # --- Diagnostic seulement : données vues à l'entraînement, pas utilisées pour T ---
    diag_json: dict = {}
    if diag_docs:
        d_logits, d_labels = collect_logits(model, tok, diag_docs, device, max_len, args.batch_size)
        if d_logits is not None and d_labels is not None:
            res = ece_pair(d_logits, d_labels, temp)
            res["n_docs"] = len(diag_docs)
            res["note"] = "vu à l'entraînement — indicatif seulement, pas utilisé pour ajuster T"
            diag_json["facturesocr"] = res

    # --- Affichage ---
    def row(name: str, r: dict) -> str:
        dom = r.get("ece_after_temp_domaine")
        extra = f"  {dom:>10.5f}" if dom is not None else ""
        return (f"  {name:<18} {r['n_docs']:>5} {r['n_tokens']:>8} "
                f"{r['ece_before']:>10.5f} {r['ece_after']:>10.5f}{extra}")

    print(f"\nTempérature optimale T (fit mélangé) : {temp:.4f} "
          f"({len(fit_docs)} docs / {int(all_fit_Y.numel())} tokens, disjoints de l'eval)")
    if temps_dom:
        print("T par domaine : " + ", ".join(f"{k}={v:.4f}" for k, v in temps_dom.items()))
    print("\nECE sur eval (données disjointes du fit, jamais vues à l'entraînement) :")
    print(f"  {'source':<18} {'docs':>5} {'tokens':>8} {'avant':>10} {'après T':>10} {'après T-dom':>10}")
    for name in [*eval_groups, "all"]:
        if name in eval_json:
            print(row(name, eval_json[name]))
    if diag_json:
        print("\nDiagnostic (vus à l'entraînement, indicatif seulement) :")
        for name, r in diag_json.items():
            print(row(name, r))

    # Table utilisée par l'inférence (veridoc/calibration/temperature.py: temperature_for)
    source_of = {"synth-test": "synthetic", "xfund-validation": "real"}
    temperature_by_source = {source_of[k]: round(v, 6) for k, v in temps_dom.items() if k in source_of}

    out_path = ckpt_path.parent / "calibration.json"
    save_calibration(
        out_path, temp, all_res["ece_before"], all_res["ece_after"], all_res["n_tokens"],
        extra={
            "temperature_by_source": temperature_by_source,
            "fit": {"n_docs": len(fit_docs), "n_tokens": int(all_fit_Y.numel()),
                    "sources": ["synth-*_test (moitié fit)", "xfund-fr_validation (moitié fit)"],
                    "temperature_by_source": {k: round(v, 6) for k, v in temps_dom.items()}},
            "eval": eval_json,
            **({"diagnostic_train": diag_json} if diag_json else {}),
        },
    )
    print(f"\nSauvegardé -> {out_path}")


if __name__ == "__main__":
    main()
