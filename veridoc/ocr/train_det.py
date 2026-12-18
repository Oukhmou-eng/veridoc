"""Entraîne le détecteur de lignes de texte (petit U-Net) from scratch.

    python -m veridoc.ocr.train_det --epochs 20
    python -m veridoc.ocr.train_det --epochs 1 --limit 40 --cpu     # essai rapide

Note affichée : précision / rappel des segments retrouvés sur det_test (recouvrement IoU >= 0.5).
Sortie : runs/ocr_det/best.pt
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Subset

from veridoc.ocr.data import DetDataset, det_collate
from veridoc.ocr.detect import boxes_from_map, match_boxes
from veridoc.ocr.models import Detector

ROOT = Path(__file__).resolve().parents[2]


def dice_loss(logits: torch.Tensor, y: torch.Tensor) -> torch.Tensor:
    p = torch.sigmoid(logits)
    inter = (p * y).sum((1, 2, 3))
    return (1 - (2 * inter + 1) / (p.sum((1, 2, 3)) + y.sum((1, 2, 3)) + 1)).mean()


@torch.no_grad()
def evaluate(model, folder: Path, device, fp16: bool, limit: int = 60) -> tuple[float, float]:
    model.eval()
    tp = n_pred = n_gold = 0
    for js in sorted(folder.glob("*.json"))[:limit]:
        gold = json.loads(js.read_text())["boxes"]
        a = np.asarray(Image.open(js.with_suffix(".jpg")).convert("L"), dtype=np.float32) / 255.0
        x = torch.from_numpy(a)[None, None].to(device)
        with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
            prob = torch.sigmoid(model(x).float())[0, 0].cpu().numpy()
        pred = boxes_from_map(prob)
        tp += match_boxes(pred, gold)
        n_pred += len(pred)
        n_gold += len(gold)
    model.train()
    return tp / max(n_pred, 1), tp / max(n_gold, 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "ocr"))
    ap.add_argument("--out", default=str(ROOT / "runs" / "ocr_det"))
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args()

    torch.manual_seed(0)
    device = torch.device("cuda" if torch.cuda.is_available() and not args.cpu else "cpu")
    fp16 = device.type == "cuda"
    data = Path(args.data)
    train = DetDataset(data / "det_train", augment=True)
    if args.limit:
        train = Subset(train, range(min(args.limit, len(train))))
    print(f"{len(train)} pages d'entraînement, appareil {device}")
    tl = DataLoader(
        train, batch_size=args.batch, shuffle=True, collate_fn=det_collate, num_workers=args.workers
    )

    model = Detector().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=args.lr, total_steps=max(args.epochs * len(tl), 1), pct_start=0.1
    )
    bce = nn.BCEWithLogitsLoss()
    scaler = torch.amp.GradScaler(enabled=fp16)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    best = -1.0
    for epoch in range(1, args.epochs + 1):
        t0, total, n = time.time(), 0.0, 0
        for xs, ys in tl:
            xs, ys = xs.to(device), ys.to(device)
            with torch.autocast(device.type, dtype=torch.float16, enabled=fp16):
                logits = model(xs)
            logits = logits.float()
            loss = bce(logits, ys) + dice_loss(logits, ys)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            total += loss.item()
            n += 1
        prec, rec = evaluate(model, data / "det_test", device, fp16)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        print(
            f"époque {epoch} : perte {total / max(n, 1):.3f}, précision {prec:.1%}, rappel {rec:.1%} "
            f"({time.time() - t0:.0f} s)",
            flush=True,
        )
        if f1 > best:
            best = f1
            torch.save({"model": model.state_dict(), "precision": prec, "recall": rec}, out / "best.pt")
    print(f"meilleur F1 : {best:.1%} -> {out / 'best.pt'}")


if __name__ == "__main__":
    main()
