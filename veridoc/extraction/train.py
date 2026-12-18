"""Entraînement du modèle d'extraction (classification de tokens), from scratch.

Usage :
    python -m veridoc.extraction.train --config configs/debug_overfit.yaml   # test : doit atteindre F1 ≈ 1
    python -m veridoc.extraction.train --config configs/extract_small.yaml   # vrai entraînement

Chaque run écrit dans runs/<nom>/ : config.yaml, log.jsonl (une ligne par évaluation),
best.pt (meilleur modèle sur la validation) et final_metrics.json.

Validation : on met de côté ~10 % des GABARITS du train (jamais les splits de test), pour choisir le
meilleur checkpoint sans jamais regarder le test.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import subprocess
import time
from collections import Counter
from glob import glob
from pathlib import Path

import numpy as np
import torch
import yaml
from torch import nn
from torch.utils.data import DataLoader

from veridoc.extraction.data import WindowDataset, drop_exam_pages, load_docs, oversample
from veridoc.extraction.metrics import field_scores
from veridoc.extraction.model import LayoutTransformer, ModelConfig
from veridoc.labels import ID2LABEL, LABELS
from veridoc.schema import Document
from veridoc.tokenizer.encode import IGNORE, load_tokenizer

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- données


def is_validation(doc: Document, share: float = 0.1) -> bool:
    """Synthétique : validation par gabarit (id = synth-<type>-<gabarit>-<graine>). Autres : par document."""
    parts = doc.id.split("-")
    key = parts[2] if doc.source.startswith("synthetic") and len(parts) > 3 else doc.id
    bucket = int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) % 1000
    return bucket < share * 1000


def limit_validation(val_docs: list[Document], limit: int | None, seed: int) -> list[Document]:
    """Limite la validation SANS perdre les petites sources : tous les documents réels (XFUND…) sont
    gardés, et seuls les synthétiques sont réduits. Avant (v5), on prenait les 500 premiers documents,
    qui étaient tous synthétiques : XFUND n'était jamais évalué."""
    synth = [d for d in val_docs if d.source.startswith("synthetic")]
    other = [d for d in val_docs if not d.source.startswith("synthetic")]
    random.Random(seed).shuffle(synth)
    if limit:
        synth = synth[: max(0, limit - len(other))]
    return other + synth


def build_datasets(cfg: dict, tok):
    files = sorted({f for pattern in cfg["data"] for f in glob(str(ROOT / pattern))})
    if not files:
        raise SystemExit(f"Aucun fichier ne correspond à {cfg['data']}")
    train_docs = load_docs(files, "train")
    train_docs, n_exam = drop_exam_pages(train_docs)
    if n_exam:
        print(f"ATTENTION : {n_exam} page(s) de l'examen plusFacteurs trouvée(s) dans les données "
              "d'entraînement : retirée(s). L'examen ne doit jamais être appris.")
    val_docs = [d for d in train_docs if is_validation(d)]
    train_docs = [d for d in train_docs if not is_validation(d)]
    random.Random(cfg["seed"]).shuffle(train_docs)
    if cfg.get("limit_train"):
        train_docs = train_docs[: cfg["limit_train"]]
    if cfg.get("validate_on_train"):  # mode « surapprendre un mini-jeu »
        val_docs = train_docs
    else:
        val_docs = limit_validation(val_docs, cfg.get("limit_val"), cfg["seed"])
    train_docs = oversample(train_docs, cfg.get("oversample"))
    ml, st = cfg["model"]["max_len"], cfg.get("stride", 128)
    return (WindowDataset(train_docs, tok, ml, st, augment=cfg.get("augment")),
            WindowDataset(val_docs, tok, ml, st), files)


# ---------------------------------------------------------------- évaluation


@torch.no_grad()
def predict(model, ds: WindowDataset, device, batch_size: int = 32, fp16: bool = False,
            banned: list[int] | None = None, temperature: float | None = None):
    """Prédit une étiquette (et une confiance) par MOT de chaque page.

    banned : identifiants d'étiquettes interdites (ex. KEY/VALUE/HEADER sur une facture) : leur
    probabilité est mise à zéro, le modèle doit choisir parmi les autres.
    temperature : si fournie, les logits sont divisés par T avant le softmax (calibration :
    T < 1 aiguise les probabilités, T > 1 les adoucit). L'argmax ne change pas.

    Si un mot apparaît dans deux fenêtres (chevauchement), on garde la prédiction la plus confiante.
    Renvoie {(doc, page): (labels, confidences)}.
    """
    model.eval()
    best: dict[tuple[int, int, int], tuple[float, int]] = {}
    loader = DataLoader(ds, batch_size=batch_size)
    for batch in loader:
        ids = batch["input_ids"].to(device)
        with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
            logits = model(ids, batch["bboxes"].to(device), batch["attention_mask"].to(device))
        logits = logits.float()
        if temperature is not None and temperature != 1.0:
            logits = logits / temperature
        if banned:
            logits[..., banned] = float("-inf")
        probs = logits.softmax(-1).cpu()
        conf, lab = probs.max(-1)
        for row, win_idx in enumerate(batch["index"].tolist()):
            enc = ds.windows[win_idx]
            d, p = ds.origin[win_idx]
            seen = set()
            for k, wid in enumerate(enc.word_ids):
                if wid is None or wid in seen:
                    continue  # seul le premier token d'un mot compte
                seen.add(wid)
                key = (d, p, wid)
                c = conf[row, k].item()
                if key not in best or c > best[key][0]:
                    best[key] = (c, lab[row, k].item())
    out = {}
    for d, doc in enumerate(ds.docs):
        for p, page in enumerate(doc.pages):
            labs, confs = [], []
            for w in range(len(page.words)):
                c, lab = best.get((d, p, w), (0.0, 0))
                labs.append(ID2LABEL[lab])
                confs.append(c)
            out[(d, p)] = (labs, confs)
    return out


def evaluate(model, ds: WindowDataset, device, fp16: bool = False) -> dict:
    preds = predict(model, ds, device, fp16=fp16)
    gold = [[w.label for w in page.words] for doc in ds.docs for page in doc.pages]
    pred = [preds[(d, p)][0] for d, doc in enumerate(ds.docs) for p, _ in enumerate(doc.pages)]
    return field_scores(gold, pred)


# ---------------------------------------------------------------- entraînement


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def lr_at(step: int, total: int, warmup: int, peak: float) -> float:
    """Montée linéaire (warmup), puis descente en cosinus jusqu'à 10 % du pic."""
    if step < warmup:
        return peak * (step + 1) / warmup
    progress = (step - warmup) / max(1, total - warmup)
    return peak * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, progress))))


def git_commit() -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def train(cfg: dict) -> dict:
    set_seed(cfg["seed"])
    device = torch.device("cuda" if torch.cuda.is_available() and not cfg.get("cpu") else "cpu")
    fp16 = bool(cfg.get("fp16", True)) and device.type == "cuda"  # fp16 seulement sur GPU, jamais bf16
    out_dir = ROOT / "runs" / cfg["name"]
    out_dir.mkdir(parents=True, exist_ok=True)

    tok = load_tokenizer(ROOT / cfg["tokenizer"])
    train_ds, val_ds, files = build_datasets(cfg, tok)
    print(f"Fichiers : {[Path(f).name for f in files]}")
    sources = Counter(d.source for d in val_ds.docs)
    print(f"Train : {len(train_ds.docs)} documents {dict(Counter(d.source for d in train_ds.docs))}, "
          f"{len(train_ds)} fenêtres, augmentation={cfg.get('augment') or 'non'}")
    print(f"Validation : {len(val_ds.docs)} documents {dict(sources)}")

    mcfg = ModelConfig(vocab_size=tok.get_vocab_size(), num_labels=len(LABELS),
                       pad_id=tok.token_to_id("[PAD]"), **cfg["model"])
    model = LayoutTransformer(mcfg)
    if cfg.get("init_from"):
        # démarre depuis un pré-entraînement MLM maison : tout sauf la tête de classification
        pre = torch.load(ROOT / cfg["init_from"], map_location="cpu", weights_only=False)
        if pre["model_config"]["vocab_size"] != mcfg.vocab_size:
            raise SystemExit("init_from : le tokenizer n'est pas le même que pour le pré-entraînement.")
        state = {k: v for k, v in pre["model"].items() if not k.startswith("classifier.")}
        if cfg.get("init_keep_head"):  # v11 : on continue un modèle d'extraction (tête comprise)
            state = dict(pre["model"])
        missing, unexpected = model.load_state_dict(state, strict=False)
        print(f"Poids chargés depuis {cfg['init_from']} (non chargés : {missing})")
    model.to(device)
    print(f"Modèle : {model.num_parameters() / 1e6:.1f} M paramètres, layout={mcfg.use_layout}, "
          f"appareil={device}, fp16={fp16}")

    # poids de classe : "O" représente ~50 % des mots, on réduit son poids pour aider les champs rares
    weights = torch.ones(len(LABELS))
    weights[0] = cfg.get("o_weight", 1.0)
    # label_smoothing (v10.1) : le modèle v10 répondait 1,00 de confiance même quand il se trompait
    loss_fn = nn.CrossEntropyLoss(weight=weights.to(device), ignore_index=IGNORE,
                                  label_smoothing=cfg.get("label_smoothing", 0.0))

    decay = [p for n, p in model.named_parameters() if p.dim() > 1 and "embeddings" not in n]
    no_decay = [p for n, p in model.named_parameters() if not (p.dim() > 1 and "embeddings" not in n)]
    opt = torch.optim.AdamW([{"params": decay, "weight_decay": cfg.get("weight_decay", 0.01)},
                             {"params": no_decay, "weight_decay": 0.0}], lr=cfg["lr"])
    scaler = torch.amp.GradScaler(device.type, enabled=fp16)

    loader = DataLoader(train_ds, batch_size=cfg["batch_size"], shuffle=True,
                        num_workers=cfg.get("num_workers", 2), drop_last=False,
                        pin_memory=device.type == "cuda")
    accum = cfg.get("grad_accum", 1)
    total_steps = cfg["epochs"] * math.ceil(len(loader) / accum)
    warmup = int(cfg.get("warmup_ratio", 0.05) * total_steps)
    print(f"Batch effectif : {cfg['batch_size'] * accum}, {total_steps} pas d'optimisation")

    with open(out_dir / "config.yaml", "w") as f:
        yaml.safe_dump({**cfg, "git_commit": git_commit()}, f, allow_unicode=True, sort_keys=False)
    log = open(out_dir / "log.jsonl", "a")
    best_f1, step, patience_left = -1.0, 0, cfg.get("patience", 5)
    start = time.time()

    for epoch in range(1, cfg["epochs"] + 1):
        model.train()
        running, n = 0.0, 0
        for i, batch in enumerate(loader):
            batch = {k: v.to(device, non_blocking=True) for k, v in batch.items()}
            with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
                logits = model(batch["input_ids"], batch["bboxes"], batch["attention_mask"])
            # la perte est calculée en fp32, plus stable
            loss = loss_fn(logits.float().view(-1, len(LABELS)), batch["labels"].view(-1)) / accum
            scaler.scale(loss).backward()
            running += loss.item() * accum
            n += 1
            if (i + 1) % accum == 0 or i + 1 == len(loader):
                for g in opt.param_groups:
                    g["lr"] = lr_at(step, total_steps, warmup, cfg["lr"])
                scaler.unscale_(opt)
                nn.utils.clip_grad_norm_(model.parameters(), cfg.get("max_grad_norm", 1.0))
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
                step += 1

        train_loss = running / max(n, 1)
        if not math.isfinite(train_loss):
            raise SystemExit("Perte NaN/inf : baisse le lr, vérifie les données (voir le plan, pièges fp16).")
        scores = evaluate(model, val_ds, device, fp16)
        # on choisit le meilleur modèle sur les champs de facture (le but du projet) s'il y en a
        f1 = scores["invoice"]["f1"] if scores["invoice"]["support"] else scores["micro"]["f1"]
        mem = torch.cuda.max_memory_allocated() / 2**20 if device.type == "cuda" else 0
        entry = {"epoch": epoch, "step": step, "train_loss": round(train_loss, 4), "val_f1": f1,
                 "val_f1_all_fields": scores["micro"]["f1"],
                 "val_precision": scores["invoice"]["precision"], "val_recall": scores["invoice"]["recall"],
                 "lr": opt.param_groups[0]["lr"], "minutes": round((time.time() - start) / 60, 1),
                 "gpu_mem_mb": round(mem)}
        log.write(json.dumps(entry) + "\n")
        log.flush()
        print(f"époque {epoch:>3} | perte {train_loss:.4f} | F1 factures {f1:.4f} | "
              f"F1 tous champs {scores['micro']['f1']:.4f} | "
              f"{entry['minutes']} min | GPU {entry['gpu_mem_mb']} Mo")

        if f1 > best_f1:
            best_f1, patience_left = f1, cfg.get("patience", 5)
            torch.save({"model": model.state_dict(), "model_config": mcfg.to_dict(), "labels": LABELS,
                        "tokenizer": cfg["tokenizer"], "epoch": epoch, "val": scores},
                       out_dir / "best.pt")
        else:
            patience_left -= 1
            if patience_left <= 0:
                print(f"Arrêt anticipé : pas de progrès depuis {cfg.get('patience', 5)} époques.")
                break

    log.close()
    final = {"best_val_f1": best_f1, "epochs_run": epoch, "minutes": round((time.time() - start) / 60, 1)}
    ckpt = torch.load(out_dir / "best.pt", map_location="cpu", weights_only=False)
    final["per_field"] = ckpt["val"]["per_field"]
    (out_dir / "final_metrics.json").write_text(json.dumps(final, indent=2, ensure_ascii=False))
    print(f"\nMeilleure F1 factures (validation) : {best_f1:.4f} (époque {ckpt['epoch']})")
    print(f"-> {out_dir / 'best.pt'}")
    print("Par champ :")
    for name, s in final["per_field"].items():
        print(f"  {name:<18} F1 {s['f1']:.3f}  "
              f"(P {s['precision']:.3f}, R {s['recall']:.3f}, n={s['support']})")
    return final


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--name", help="remplace le nom du run")
    args = ap.parse_args()
    cfg = yaml.safe_load(Path(args.config).read_text())
    if args.name:
        cfg["name"] = args.name
    train(cfg)


if __name__ == "__main__":
    main()
