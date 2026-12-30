import pytest

from veridoc.extraction import routing


@pytest.mark.parametrize(("kind", "name"), [
    ("image", "ocr"), ("pdf-scan", "ocr"), ("pdf-digital", "pdf"),
    ("xlsx", "excel"), ("docx", "word"),
])
def test_selection(kind, name, tmp_path, monkeypatch):
    monkeypatch.setattr(routing, "ROOT", tmp_path)
    assert routing.select_model(kind) == routing.V19
    path = tmp_path / "runs/v20" / name / "best.pt"
    path.parent.mkdir(parents=True)
    path.touch()
    assert routing.select_model(kind) == path
    assert routing.model_label(path) == f"v20 · {name.upper()}"
    assert routing.select_model(kind, "v19") == routing.V19
    assert routing.select_model(kind, "custom.pt") == tmp_path / "custom.pt"
    assert routing.second_model(path, "auto") is None
    second = tmp_path / "runs/v21_mix" / name / "best.pt"
    second.parent.mkdir(parents=True)
    second.touch()
    second.with_name("calibration.json").touch()
    assert routing.second_model(path, "auto") == (second if name in {"pdf", "ocr"} else None)
    assert routing.second_model(path, path) is None
    if name == "pdf":
        assert routing.select_model("docx", via_pdf=True) == path
        assert routing.select_model("xlsx", via_pdf=True) == path
