"""Temperature scaling et calcul de l'ECE (Expected Calibration Error)."""

from __future__ import annotations

import json
from pathlib import Path

import torch
import torch.nn.functional as F


def compute_ece(logits: torch.Tensor, labels: torch.Tensor, n_bins: int = 15) -> float:
    """Calcule l'ECE sur des logits (N, C) et labels (N,) déjà filtrés (sans ignore_index)."""
    probs = F.softmax(logits.float(), dim=-1)
    confs, preds = probs.max(dim=-1)
    correct = preds.eq(labels).float()

    ece = torch.zeros(1, device=logits.device)
    bin_boundaries = torch.linspace(0, 1, n_bins + 1, device=logits.device)
    for i in range(n_bins):
        lo, hi = bin_boundaries[i], bin_boundaries[i + 1]
        in_bin = (confs > lo) & (confs <= hi) if i > 0 else (confs >= lo) & (confs <= hi)
        prop = in_bin.float().mean()
        if prop.item() > 0:
            acc_in_bin = correct[in_bin].mean()
            conf_in_bin = confs[in_bin].mean()
            ece += torch.abs(conf_in_bin - acc_in_bin) * prop
    return float(ece.item())


def fit_temperature(
    logits: torch.Tensor,
    labels: torch.Tensor,
    init_temp: float = 1.0,
    max_iter: int = 50,
    lr: float = 0.05,
) -> float:
    """Optimise un scalaire T > 0 pour minimiser la cross-entropy (NLL) sur la validation."""
    logits = logits.float().detach()
    labels = labels.long().detach()
    log_temp = torch.tensor(
        float(torch.log(torch.tensor(init_temp))), requires_grad=True, device=logits.device
    )

    optimizer = torch.optim.LBFGS([log_temp], lr=lr, max_iter=max_iter)

    def _closure():
        optimizer.zero_grad()
        temp = torch.exp(log_temp).clamp(0.05, 20.0)
        loss = F.cross_entropy(logits / temp, labels)
        loss.backward()
        return loss

    optimizer.step(_closure)
    return float(torch.exp(log_temp).clamp(0.05, 20.0).item())


def save_calibration(path: Path | str, temperature: float, ece_before: float, ece_after: float,
                     n_tokens: int, extra: dict | None = None) -> None:
    path = Path(path)
    data = {
        "temperature": round(temperature, 6),
        "ece_before": round(ece_before, 6),
        "ece_after": round(ece_after, 6),
        "n_tokens": int(n_tokens),
    }
    if extra:
        data.update(extra)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_temperature(path: Path | str, default: float = 1.0) -> float:
    p = Path(path)
    if not p.exists():
        return default
    return float(json.loads(p.read_text(encoding="utf-8")).get("temperature", default))


def temperature_for(source: str, temps: dict[str, float]) -> float:
    """T adaptée à la source du document.

    Clés de `temps` = préfixes de `Document.source` : « synthetic » (documents générés) sinon
    « real » (formulaires, scans, documents utilisateur). Table vide -> 1.0 (aucun réglage).
    """
    if not temps:
        return 1.0
    for prefix, t in temps.items():
        if source.startswith(prefix):
            return float(t)
    return float(temps.get("real", 1.0))


def load_temperatures(calibration_json: Path | str) -> dict[str, float]:
    """Lit « temperature_by_source » dans calibration.json ; {} si absent (pas de calibration)."""
    p = Path(calibration_json)
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    table = data.get("temperature_by_source")
    if not isinstance(table, dict) or not table:
        return {}
    return {str(k): float(v) for k, v in table.items()}
