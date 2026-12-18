"""Vérifie que PyTorch voit la GPU et qu'un petit entraînement en fp16 fonctionne.

Usage : python scripts/check_gpu.py
Réussite : la dernière ligne affiche "OK".
La RTX 2060 (Turing) gère le fp16 mais pas le bf16 : on n'utilise jamais bfloat16.
"""

from __future__ import annotations

import time

import torch
from torch import nn


def main() -> None:
    print(f"PyTorch {torch.__version__}, CUDA compilé : {torch.version.cuda}")
    if not torch.cuda.is_available():
        raise SystemExit("ÉCHEC : torch.cuda.is_available() est False. Voir docs/INSTALL_WSL2.md.")

    dev = torch.device("cuda")
    props = torch.cuda.get_device_properties(dev)
    print(f"GPU : {props.name}, {props.total_memory / 2**30:.1f} Go, "
          f"capacité {props.major}.{props.minor}")
    print(f"bf16 supporté : {torch.cuda.is_bf16_supported()} (attendu False sur une RTX 2060)")

    # Données synthétiques : classer des points selon le signe de la somme de leurs coordonnées.
    torch.manual_seed(0)
    x = torch.randn(20_000, 64, device=dev)
    y = (x.sum(dim=1) > 0).long()

    model = nn.Sequential(nn.Linear(64, 256), nn.ReLU(), nn.Linear(256, 2)).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3)
    scaler = torch.amp.GradScaler("cuda")

    start = time.time()
    for epoch in range(5):
        for i in range(0, len(x), 256):
            xb, yb = x[i : i + 256], y[i : i + 256]
            with torch.autocast("cuda", dtype=torch.float16):
                loss = nn.functional.cross_entropy(model(xb), yb)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16):
            acc = (model(x).argmax(1) == y).float().mean().item()
        print(f"époque {epoch + 1} : perte {loss.item():.4f}, exactitude {acc:.3f}")

    if not torch.isfinite(loss):
        raise SystemExit("ÉCHEC : perte NaN ou infinie en fp16.")
    peak = torch.cuda.max_memory_allocated() / 2**20
    print(f"Temps : {time.time() - start:.1f} s, mémoire GPU max : {peak:.0f} Mo")
    if acc < 0.9:
        raise SystemExit(f"ÉCHEC : exactitude {acc:.3f} trop basse, quelque chose cloche.")
    print("OK")


if __name__ == "__main__":
    main()
