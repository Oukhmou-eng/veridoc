"""Pré-entraînement auto-supervisé (MLM), from scratch, sans aucune étiquette.

Idée : on cache 15 % des tokens d'une page, en GARDANT leurs boîtes, et le modèle doit deviner
les tokens cachés. Pour réussir, il doit comprendre que le nombre en bas à droite après « Net à payer »
ressemble à un montant, qu'une date suit « Échéance », etc. Il apprend la langue ET la mise en page des
factures, sans qu'on lui dise ce qu'est un champ.

Ensuite, train.py peut démarrer depuis ces poids (`init_from:`) au lieu de partir du hasard.
C'est toujours from scratch : aucun poids externe, tout vient de tes propres documents.

Usage :
    python -m veridoc.extraction.pretrain --config configs/pretrain_small.yaml
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from glob import glob
from pathlib import Path

import torch
import yaml
from torch import nn
from torch.utils.data import DataLoader

from veridoc.extraction.data import WindowDataset, oversample
from veridoc.extraction.model import LayoutTransformer, ModelConfig
from veridoc.extraction.train import ROOT, git_commit, is_validation, limit_validation, lr_at, set_seed
from veridoc.labels import LABELS
from veridoc.schema import read_jsonl
from veridoc.tokenizer.encode import IGNORE, load_tokenizer


def mask_tokens(input_ids: torch.Tensor, attention_mask: torch.Tensor, vocab_size: int, mask_id: int,
                n_special: int, prob: float = 0.15, generator: torch.Generator | None = None):
    """Masquage BERT : parmi les tokens choisis (15 %), 80 % -> [MASK], 10 % -> token au hasard,
    10 % inchangés. Renvoie (entrées masquées, cibles) ; cible = IGNORE hors des tokens choisis."""
    ids = input_ids.clone()
    targets = torch.full_like(ids, IGNORE)
    candidates = (attention_mask == 1) & (ids >= n_special)  # jamais [CLS], [SEP], [PAD]
    chosen = (torch.rand(ids.shape, generator=generator) < prob) & candidates
    targets[chosen] = ids[chosen]
    roll = torch.rand(ids.shape, generator=generator)
    ids[chosen & (roll < 0.8)] = mask_id
    random_tok = chosen & (roll >= 0.8) & (roll < 0.9)
    ids[random_tok] = torch.randint(n_special, vocab_size, (int(random_tok.sum()),), generator=generator)
    return ids, targets


def pretrain(cfg: dict) -> dict:
    set_seed(cfg["seed"])
    device = torch.device("cuda" if torch.cuda.is_available() and not cfg.get("cpu") else "cpu")
    fp16 = bool(cfg.get("fp16", True)) and device.type == "cuda"
    out_dir = ROOT / "runs" / cfg["name"]
    out_dir.mkdir(parents=True, exist_ok=True)

    tok = load_tokenizer(ROOT / cfg["tokenizer"])
    files = sorted({f for pattern in cfg["data"] for f in glob(str(ROOT / pattern))})
    # toutes les pages des splits train, étiquetées ou non ; jamais le test
    docs = [d for f in files for d in read_jsonl(f) if d.split == "train"]
    val_docs = limit_validation([d for d in docs if is_validation(d)], cfg.get("limit_val", 300), cfg["seed"])
    train_docs = [d for d in docs if not is_validation(d)]
    random.Random(cfg["seed"]).shuffle(train_docs)
    if cfg.get("limit_train"):
        train_docs = train_docs[: cfg["limit_train"]]
    ml = cfg["model"]["max_len"]
    train_ds = WindowDataset(oversample(train_docs, cfg.get("oversample")), tok, ml, cfg.get("stride", 128),
                             augment=cfg.get("augment"))
    val_ds = WindowDataset(val_docs, tok, ml, cfg.get("stride", 128))
    print(f"Pré-entraînement : {len(train_docs)} documents ({len(train_ds)} fenêtres), "
          f"validation {len(val_docs)} documents")

    vocab = tok.get_vocab_size()
    mask_id, n_special = tok.token_to_id("[MASK]"), 5
    mcfg = ModelConfig(vocab_size=vocab, num_labels=len(LABELS), pad_id=tok.token_to_id("[PAD]"),
                       **cfg["model"])
    model = LayoutTransformer(mcfg).to(device)
    print(f"Modèle : {model.num_parameters() / 1e6:.1f} M paramètres, appareil={device}, fp16={fp16}")

    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=cfg.get("weight_decay", 0.01))
    scaler = torch.amp.GradScaler(device.type, enabled=fp16)
    loader = DataLoader(train_ds, batch_size=cfg["batch_size"], shuffle=True,
                        num_workers=cfg.get("num_workers", 2), pin_memory=device.type == "cuda")
    accum = cfg.get("grad_accum", 1)
    total = cfg["epochs"] * math.ceil(len(loader) / accum)
    warmup = int(cfg.get("warmup_ratio", 0.05) * total)
    loss_fn = nn.CrossEntropyLoss(ignore_index=IGNORE)

    with open(out_dir / "config.yaml", "w") as f:
        yaml.safe_dump({**cfg, "git_commit": git_commit()}, f, allow_unicode=True, sort_keys=False)

    @torch.no_grad()
    def val_loss() -> tuple[float, float]:
        model.eval()
        g = torch.Generator().manual_seed(123)  # même masquage à chaque évaluation : comparable
        tot, n, correct, count = 0.0, 0, 0, 0
        for batch in DataLoader(val_ds, batch_size=cfg["batch_size"]):
            ids, tgt = mask_tokens(batch["input_ids"], batch["attention_mask"], vocab, mask_id, n_special,
                                   generator=g)
            with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
                logits = model.mlm_logits(ids.to(device), batch["bboxes"].to(device),
                                          batch["attention_mask"].to(device))
            tgt = tgt.to(device)
            tot += loss_fn(logits.float().view(-1, vocab), tgt.view(-1)).item()
            n += 1
            sel = tgt != IGNORE
            correct += (logits.argmax(-1)[sel] == tgt[sel]).sum().item()
            count += sel.sum().item()
        model.train()
        return tot / max(n, 1), correct / max(count, 1)

    log = open(out_dir / "log.jsonl", "a")
    best, step, start = math.inf, 0, time.time()
    for epoch in range(1, cfg["epochs"] + 1):
        model.train()
        running, nb = 0.0, 0
        for i, batch in enumerate(loader):
            ids, tgt = mask_tokens(batch["input_ids"], batch["attention_mask"], vocab, mask_id, n_special)
            with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
                logits = model.mlm_logits(ids.to(device), batch["bboxes"].to(device),
                                          batch["attention_mask"].to(device))
            loss = loss_fn(logits.float().view(-1, vocab), tgt.to(device).view(-1)) / accum
            scaler.scale(loss).backward()
            running += loss.item() * accum
            nb += 1
            if (i + 1) % accum == 0 or i + 1 == len(loader):
                for g in opt.param_groups:
                    g["lr"] = lr_at(step, total, warmup, cfg["lr"])
                scaler.unscale_(opt)
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
                step += 1
        train_loss = running / max(nb, 1)
        if not math.isfinite(train_loss):
            raise SystemExit("Perte NaN/inf : baisse le lr.")
        vl, acc = val_loss()
        mem = torch.cuda.max_memory_allocated() / 2**20 if device.type == "cuda" else 0
        entry = {"epoch": epoch, "train_loss": round(train_loss, 4), "val_loss": round(vl, 4),
                 "val_mask_accuracy": round(acc, 4), "minutes": round((time.time() - start) / 60, 1),
                 "gpu_mem_mb": round(mem)}
        log.write(json.dumps(entry) + "\n")
        log.flush()
        print(f"époque {epoch:>3} | perte {train_loss:.4f} | perte val {vl:.4f} | "
              f"tokens masqués retrouvés {100 * acc:.1f} % | {entry['minutes']} min | "
              f"GPU {entry['gpu_mem_mb']} Mo")
        if vl < best:
            best = vl
            torch.save({"model": model.state_dict(), "model_config": mcfg.to_dict(),
                        "tokenizer": cfg["tokenizer"], "epoch": epoch}, out_dir / "best.pt")
    log.close()
    print(f"\nMeilleure perte de validation : {best:.4f} -> {out_dir / 'best.pt'}")
    print(f"Pour l'utiliser : init_from: runs/{cfg['name']}/best.pt dans la config d'extraction.")
    return {"best_val_loss": best}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    pretrain(yaml.safe_load(Path(args.config).read_text()))


if __name__ == "__main__":
    main()
