"""Entraîne le lecteur OCR (CRNN + CTC) from scratch sur les segments préparés par make_ocr_data.py.

    python -m veridoc.ocr.train_rec --epochs 12
    python -m veridoc.ocr.train_rec --epochs 1 --limit 2000 --cpu     # essai rapide

Note affichée : CER (taux d'erreur par caractère) et part des segments lus sans aucune faute.
Sortie : runs/ocr_rec/best.pt
"""

from __future__ import annotations

import argparse
import random
import time
from glob import glob
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import DataLoader, Sampler

from veridoc.ocr.charset import decode
from veridoc.ocr.data import RecDataset, rec_collate
from veridoc.ocr.models import Recognizer

ROOT = Path(__file__).resolve().parents[2]


class WidthBuckets(Sampler):
    """Lots d'images de largeurs voisines (moins de blanc ajouté), dans un ordre au hasard."""

    def __init__(self, widths: list[int], batch: int, seed: int = 0):
        self.widths, self.batch, self.epoch, self.seed = widths, batch, 0, seed

    def __iter__(self):
        rng = random.Random(self.seed + self.epoch)
        self.epoch += 1
        idx = list(range(len(self.widths)))
        rng.shuffle(idx)
        batches = []
        for k in range(0, len(idx), self.batch * 50):
            chunk = sorted(idx[k : k + self.batch * 50], key=lambda i: self.widths[i])
            batches += [chunk[j : j + self.batch] for j in range(0, len(chunk), self.batch)]
        rng.shuffle(batches)
        return iter(batches)

    def __len__(self) -> int:
        return (len(self.widths) + self.batch - 1) // self.batch


def greedy(logits: torch.Tensor) -> list[list[int]]:
    """Décodage CTC simple : on prend le meilleur caractère à chaque pas, on retire répétitions et blancs."""
    out = []
    for seq in logits.argmax(-1).tolist():
        ids, prev = [], 0
        for c in seq:
            if c != prev and c != 0:
                ids.append(c)
            prev = c
        out.append(ids)
    return out


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


@torch.no_grad()
def evaluate(model, loader, device, fp16: bool) -> tuple[float, float]:
    model.eval()
    errors = chars = exact = n = 0
    for xs, _, _, _, texts in loader:
        with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
            logits = model(xs.to(device))
        for ids, t in zip(greedy(logits.float()), texts, strict=True):
            p = decode(ids)
            errors += edit_distance(p, t)
            chars += max(len(t), 1)
            exact += p == t
            n += 1
    model.train()
    return errors / max(chars, 1), exact / max(n, 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "ocr"))
    ap.add_argument("--out", default=str(ROOT / "runs" / "ocr_rec"))
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--limit", type=int, default=None, help="n'utiliser que N segments (essai)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--init", default=None, help="repartir de ces poids (ex. runs/ocr_rec/best.pt)")
    args = ap.parse_args()

    torch.manual_seed(0)
    random.seed(0)
    device = torch.device("cuda" if torch.cuda.is_available() and not args.cpu else "cpu")
    fp16 = device.type == "cuda"
    train = RecDataset(sorted(glob(f"{args.data}/rec_train_*.npz")), augment=True, limit=args.limit)
    test = RecDataset(sorted(glob(f"{args.data}/rec_test_*.npz")), limit=3000)
    print(f"{len(train)} segments d'entraînement, {len(test)} de test, appareil {device}")
    sampler = WidthBuckets([a.shape[1] for a, _ in train.items], args.batch)
    tl = DataLoader(train, batch_sampler=sampler, collate_fn=rec_collate, num_workers=args.workers)
    vl = DataLoader(test, batch_size=args.batch, collate_fn=rec_collate, num_workers=args.workers)

    model = Recognizer()
    if args.init:
        model.load_state_dict(torch.load(args.init, map_location="cpu", weights_only=True)["model"])
        print(f"poids de départ : {args.init}")
    model = model.to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    steps = args.epochs * len(tl)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=max(steps, 1), pct_start=0.1)
    ctc = nn.CTCLoss(blank=0, zero_infinity=True)
    scaler = torch.amp.GradScaler(enabled=fp16)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    best = float("inf")
    for epoch in range(1, args.epochs + 1):
        t0, total, n = time.time(), 0.0, 0
        for xs, targets, x_len, t_len, _ in tl:
            with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
                logits = model(xs.to(device))
            logp = logits.float().log_softmax(-1).transpose(0, 1)  # (T, B, C)
            loss = ctc(logp, targets.to(device), x_len.to(device), t_len.to(device))
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            scaler.step(opt)
            scaler.update()
            sched.step()
            total += loss.item()
            n += 1
        cer, acc = evaluate(model, vl, device, fp16)
        print(
            f"époque {epoch} : perte {total / max(n, 1):.3f}, CER test {cer:.2%}, segments justes {acc:.1%} "
            f"({time.time() - t0:.0f} s)",
            flush=True,
        )
        if cer < best:
            best = cer
            torch.save({"model": model.state_dict(), "cer": cer, "acc": acc}, out / "best.pt")
    print(f"meilleur CER : {best:.2%} -> {out / 'best.pt'}")


if __name__ == "__main__":
    main()
