import pytest

torch = pytest.importorskip("torch")  # la CI n'installe pas PyTorch : ces tests y sont sautés

from veridoc.extraction.metrics import field_scores  # noqa: E402
from veridoc.extraction.model import LayoutTransformer, ModelConfig  # noqa: E402
from veridoc.extraction.train import is_validation, lr_at  # noqa: E402


def _batch(b=2, n=16, vocab=50):
    ids = torch.randint(5, vocab, (b, n))
    x0 = torch.randint(0, 500, (b, n))
    y0 = torch.randint(0, 500, (b, n))
    boxes = torch.stack([x0, y0, x0 + 20, y0 + 10], -1)
    mask = torch.ones(b, n, dtype=torch.long)
    if b > 1:
        mask[1, 10:] = 0
    return ids, boxes, mask


@pytest.mark.parametrize("use_layout", [True, False])
def test_forward_shapes(use_layout):
    m = LayoutTransformer(
        ModelConfig(vocab_size=50, num_labels=7, hidden=32, layers=2, heads=2, ffn=64, use_layout=use_layout)
    )
    ids, boxes, mask = _batch()
    assert m(ids, boxes, mask).shape == (2, 16, 7)
    assert m.mlm_logits(ids, boxes, mask).shape == (2, 16, 50)


def test_layout_changes_output():
    torch.manual_seed(0)
    m = LayoutTransformer(
        ModelConfig(vocab_size=50, num_labels=7, hidden=32, layers=1, heads=2, ffn=64, dropout=0.0)
    ).eval()
    ids, boxes, mask = _batch(b=1)
    moved = boxes.clone()
    moved[..., [0, 2]] += 300
    assert not torch.allclose(m(ids, boxes, mask), m(ids, moved, mask))


def test_tiny_model_learns_a_rule():
    """Étiquette 1 si le token est en bas de la page : seule la boîte le dit."""
    torch.manual_seed(0)
    m = LayoutTransformer(
        ModelConfig(vocab_size=50, num_labels=2, hidden=32, layers=1, heads=2, ffn=64, dropout=0.0)
    )
    opt = torch.optim.AdamW(m.parameters(), lr=3e-3)
    for _ in range(150):
        ids, boxes, mask = _batch(b=8)
        mask[:] = 1
        y = (boxes[..., 1] > 250).long()
        loss = torch.nn.functional.cross_entropy(m(ids, boxes, mask).view(-1, 2), y.view(-1))
        opt.zero_grad()
        loss.backward()
        opt.step()
    ids, boxes, mask = _batch(b=8)
    mask[:] = 1
    acc = (m(ids, boxes, mask).argmax(-1) == (boxes[..., 1] > 250).long()).float().mean()
    assert acc > 0.9


def test_lr_schedule():
    assert lr_at(0, 100, 10, 1.0) == pytest.approx(0.1)
    assert lr_at(10, 100, 10, 1.0) == pytest.approx(1.0)
    assert lr_at(100, 100, 10, 1.0) == pytest.approx(0.1)


def test_field_scores():
    s = field_scores([["B-DATE", "I-DATE", "O", "B-TOTAL"]], [["B-DATE", "I-DATE", "O", "B-TAX"]])
    assert s["micro"]["f1"] == 0.5
    assert s["per_field"]["DATE"]["f1"] == 1.0


def test_validation_split_is_by_template():
    from veridoc.schema import Document

    a = Document(id="synth-fr-abcd1234-1", source="synthetic-fr", split="train")
    b = Document(id="synth-fr-abcd1234-999", source="synthetic-fr", split="train")
    assert is_validation(a) == is_validation(b)


def test_mask_tokens_respects_specials_and_padding():
    from veridoc.extraction.pretrain import mask_tokens

    ids = torch.tensor([[2, 10, 11, 12, 13, 14, 15, 16, 3, 0, 0]])
    mask = torch.tensor([[1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0]])
    g = torch.Generator().manual_seed(0)
    new, tgt = mask_tokens(ids, mask, vocab_size=50, mask_id=4, n_special=5, prob=1.0, generator=g)
    assert (tgt[0, 1:8] == ids[0, 1:8]).all()  # tous les vrais tokens choisis (prob=1)
    assert (tgt[0, [0, 8, 9, 10]] == -100).all()  # jamais [CLS], [SEP], [PAD]
    assert (new[0, [0, 8, 9, 10]] == ids[0, [0, 8, 9, 10]]).all()


def test_field_scores_invoice_only():
    s = field_scores([["B-TOTAL", "B-KEY"]], [["B-TOTAL", "O"]])
    assert s["invoice"]["f1"] == 1.0 and s["micro"]["f1"] < 1.0


def test_limit_validation_keeps_real_documents():
    from veridoc.extraction.train import limit_validation
    from veridoc.schema import Document

    synth = [Document(id=f"synth-fr-aaaa0000-{i}", source="synthetic-fr", split="train") for i in range(50)]
    real = [Document(id=f"xfund-fr-train-{i}", source="xfund-fr", split="train") for i in range(5)]
    out = limit_validation(synth + real, 20, seed=0)
    assert len(out) == 20 and sum(d.source == "xfund-fr" for d in out) == 5


def test_augment_window_keeps_specials_and_valid_boxes():
    from veridoc.extraction.data import augment_window

    ids = torch.tensor([2, 10, 11, 12, 3, 0])
    boxes = torch.tensor(
        [
            [0, 0, 0, 0],
            [10, 10, 50, 20],
            [990, 980, 1000, 1000],
            [400, 400, 400, 400],
            [1000, 1000, 1000, 1000],
            [0, 0, 0, 0],
        ]
    )
    real = torch.tensor([False, True, True, True, False, False])
    torch.manual_seed(0)
    for _ in range(50):
        new_ids, new_boxes = augment_window(ids, boxes, real, vocab_size=50, token_noise=0.5)
        assert (new_boxes[~real] == boxes[~real]).all() and (new_ids[~real] == ids[~real]).all()
        assert new_boxes.min() >= 0 and new_boxes.max() <= 1000
        assert (new_boxes[:, 0] <= new_boxes[:, 2]).all() and (new_boxes[:, 1] <= new_boxes[:, 3]).all()


def test_oversample():
    from veridoc.extraction.data import oversample
    from veridoc.schema import Document

    docs = [
        Document(id="a", source="synthetic-fr", split="train"),
        Document(id="b", source="xfund-fr", split="train"),
    ]
    assert [d.id for d in oversample(docs, {"xfund-fr": 3})] == ["a", "b", "b", "b"]


def test_predict_never_returns_banned_labels(tmp_path):
    """invoice_only : KEY/VALUE/HEADER interdites, même pour un modèle qui ne sait rien."""
    from veridoc.extraction.data import WindowDataset
    from veridoc.extraction.train import predict
    from veridoc.labels import GENERIC_FIELDS, LABEL2ID, LABELS
    from veridoc.synth.invoice_pro import generate_invoice
    from veridoc.tokenizer.train import train_tokenizer

    doc = generate_invoice(3, tmp_path)
    words = [w.text for w in doc.pages[0].words] * 3
    tok = train_tokenizer(words, vocab_size=300, out_path=tmp_path / "t.json")
    torch.manual_seed(0)
    m = LayoutTransformer(
        ModelConfig(
            vocab_size=tok.get_vocab_size(),
            num_labels=len(LABELS),
            hidden=32,
            layers=1,
            heads=2,
            ffn=64,
            max_len=128,
        )
    )
    with torch.no_grad():  # biais énorme vers KEY : sans interdiction, tout serait KEY
        m.classifier.bias[LABEL2ID["B-KEY"]] = 50.0
    ds = WindowDataset([doc], tok, 128, stride=32)
    banned = [i for lab, i in LABEL2ID.items() if lab.partition("-")[2] in GENERIC_FIELDS]
    labels, _ = predict(m, ds, torch.device("cpu"), banned=banned)[(0, 0)]
    assert not any(lab.partition("-")[2] in GENERIC_FIELDS for lab in labels)
    labels, _ = predict(m, ds, torch.device("cpu"))[(0, 0)]
    assert labels.count("B-KEY") > len(labels) // 2


def test_join_split_amounts():
    from veridoc.extraction.infer import join_split_amounts
    from veridoc.schema import Word

    words = [
        Word("Total", (100, 10, 140, 20)),
        Word("TTC", (145, 10, 170, 20)),
        Word("5", (600, 10, 608, 20)),
        Word("765,00", (613, 10, 660, 20)),
        Word("MAD", (665, 10, 690, 20)),
    ]
    labels = ["O", "O", "B-TOTAL", "B-SUBTOTAL", "B-CURRENCY"]
    confs = [0.9, 0.9, 0.95, 0.6, 0.9]
    assert join_split_amounts(words, labels, confs) == ["O", "O", "B-TOTAL", "I-TOTAL", "B-CURRENCY"]
    # deux montants de colonnes différentes (écart large) : rien ne change
    far = [Word("12", (100, 10, 115, 20)), Word("450,00", (300, 10, 345, 20))]
    assert join_split_amounts(far, ["B-ITEM_QTY", "B-ITEM_PRICE"], [0.9, 0.9]) == [
        "B-ITEM_QTY",
        "B-ITEM_PRICE",
    ]
