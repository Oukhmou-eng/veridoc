"""Choix de l'extracteur après lecture du document."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V19 = ROOT / "runs/extract_v19/best.pt"
SPECIALISTS = {"pdf-digital": "pdf", "pdf-scan": "ocr", "image": "ocr", "docx": "word", "xlsx": "excel"}


def select_model(kind: str, model: str | Path = "auto", *, via_pdf: bool = False) -> Path:
    if str(model) == "v19":
        return V19
    if str(model) != "auto":
        return ROOT / Path(model).expanduser()
    if via_pdf and kind in ("docx", "xlsx"):
        kind = "pdf-digital"
    specialist = SPECIALISTS.get(kind)
    if specialist:
        path = ROOT / "runs/v20" / specialist / "best.pt"
        if path.is_file():
            return path
    return V19


def second_model(path: Path, mode: str | Path) -> Path | None:
    """Un modèle explicite reste isolé, y compris pour une comparaison avec la v20."""
    if str(mode) != "auto" or path.parent.name not in {"pdf", "ocr"}:
        return None
    if path.parent.parent != ROOT / "runs/v20":
        return None
    candidate = ROOT / "runs/v21_mix" / path.parent.name / "best.pt"
    return candidate if candidate.is_file() and candidate.with_name("calibration.json").is_file() else None


def model_label(path: Path) -> str:
    if path == V19:
        return "v19"
    if path.parent.parent.parent == ROOT / "runs" and path.parent.parent.name.startswith("v"):
        return f"{path.parent.parent.name} · {path.parent.name.upper()}"
    return path.parent.name if path.name == "best.pt" else path.name
