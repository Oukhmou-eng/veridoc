import json

import torch
import torch.nn.functional as F

from veridoc.calibration.split import bucket_of, split_fit_eval
from veridoc.calibration.temperature import (
    compute_ece,
    fit_temperature,
    load_temperature,
    load_temperatures,
    save_calibration,
    temperature_for,
)
from veridoc.schema import Document


def _doc(i: int) -> Document:
    return Document(id=f"doc-{i}", source="test", split="test")


def test_split_fit_eval_is_deterministic_and_disjoint():
    docs = [_doc(i) for i in range(300)]
    fit, ev = split_fit_eval(docs)
    assert len(fit) + len(ev) == len(docs)
    assert {d.id for d in fit}.isdisjoint({d.id for d in ev})
    assert 80 <= len(fit) <= 220  # ~50/50
    fit2, ev2 = split_fit_eval(docs)
    assert [d.id for d in fit2] == [d.id for d in fit]
    assert [d.id for d in ev2] == [d.id for d in ev]
    assert bucket_of("doc-0") == bucket_of("doc-0")
    assert bucket_of("doc-0") in {"fit", "eval"}


def test_ece_is_tiny_for_confident_and_correct_predictions():
    labels = torch.tensor([0, 1, 2, 1, 0])
    logits = torch.full((5, 3), -30.0)
    logits[torch.arange(5), labels] = 30.0
    assert compute_ece(logits, labels) < 1e-3


def test_fit_temperature_reduces_ece_on_underconfident_logits():
    g = torch.Generator().manual_seed(0)
    labels = torch.randint(0, 5, (2000,), generator=g)
    logits = F.one_hot(labels, 5).float()  # toujours correct, mais confiance ~0.40
    before = compute_ece(logits, labels)
    temp = fit_temperature(logits, labels)
    after = compute_ece(logits / temp, labels)
    assert temp < 1.0  # modèle sous-confiant -> on aiguise
    assert after < before


def test_save_calibration_with_extra_roundtrip(tmp_path):
    p = tmp_path / "calibration.json"
    save_calibration(p, 0.636, 0.127, 0.0066, 1234, extra={"eval": {"all": {"ece_after": 0.0066}}})
    assert load_temperature(p) == 0.636
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["n_tokens"] == 1234
    assert data["ece_after"] == 0.0066
    assert data["eval"]["all"]["ece_after"] == 0.0066


def test_temperature_for_source():
    temps = {"synthetic": 0.6358, "real": 1.1274}
    assert temperature_for("synthetic-pro", temps) == 0.6358
    assert temperature_for("synthetic-xlsx", temps) == 0.6358
    assert temperature_for("xfund-fr", temps) == 1.1274
    assert temperature_for("facturesocr", temps) == 1.1274
    assert temperature_for("user", temps) == 1.1274
    assert temperature_for("synthetic-fr", {}) == 1.0  # pas de calibration -> aucun réglage


def test_load_temperatures_from_calibration_json(tmp_path):
    p = tmp_path / "calibration.json"
    p.write_text(json.dumps({"temperature": 0.78, "temperature_by_source": {"synthetic": 0.6, "real": 1.1}}))
    assert load_temperatures(p) == {"synthetic": 0.6, "real": 1.1}
    assert load_temperatures(tmp_path / "absent.json") == {}


def test_predict_temperature_keeps_labels_and_sharpens_confidence(tmp_path):
    from veridoc.extraction.data import WindowDataset
    from veridoc.extraction.model import LayoutTransformer, ModelConfig
    from veridoc.extraction.train import predict
    from veridoc.synth.invoice_pro import generate_invoice
    from veridoc.tokenizer.train import train_tokenizer

    doc = generate_invoice(3, tmp_path)
    words = [w.text for w in doc.pages[0].words]
    tok = train_tokenizer(words, vocab_size=200, out_path=tmp_path / "t.json")
    torch.manual_seed(0)
    m = LayoutTransformer(
        ModelConfig(vocab_size=tok.get_vocab_size(), num_labels=7, hidden=16, layers=1, heads=2,
                    ffn=32, max_len=128)
    )
    ds = WindowDataset([doc], tok, 128, stride=32)
    device = torch.device("cpu")
    labels_1, conf_1 = predict(m, ds, device)[(0, 0)]
    labels_2, conf_2 = predict(m, ds, device, temperature=0.5)[(0, 0)]
    assert labels_1 == labels_2  # T ne change jamais l'étiquette prédite
    assert all(b >= a - 1e-6 for a, b in zip(conf_1, conf_2, strict=True))  # T < 1 : plus tranchée
