from veridoc.labels import LABEL2ID
from veridoc.schema import Page, Word
from veridoc.synth.invoice_fr import generate_invoice
from veridoc.tokenizer.encode import IGNORE, encode_page
from veridoc.tokenizer.train import train_tokenizer


def _tokenizer(tmp_path):
    docs = [generate_invoice(s, tmp_path) for s in range(30)]
    words = [w.text for d in docs for w in d.pages[0].words]
    return train_tokenizer(words, vocab_size=800, out_path=tmp_path / "tok.json"), docs


def test_tokenizer_keeps_case_accents_and_splits_digits(tmp_path):
    tok, _ = _tokenizer(tmp_path)
    toks = tok.encode("Échéance 1234,56").tokens
    assert toks[-7:] == ["1", "2", "3", "4", ",", "5", "6"]
    assert "".join(t.removeprefix("##") for t in toks[:-7]) == "Échéance"
    assert tok.token_to_id("[UNK]") not in tok.encode("TTC é è à ç €").ids


def test_encode_page_labels_first_subtoken_only(tmp_path):
    tok, docs = _tokenizer(tmp_path)
    page = docs[0].pages[0]
    [enc] = encode_page(tok, page)
    assert len(enc.input_ids) == len(enc.bboxes) == len(enc.labels) == len(enc.word_ids) == 512
    # chaque mot a exactement une étiquette non ignorée, égale à la sienne
    seen = {}
    for lab, wid in zip(enc.labels, enc.word_ids, strict=True):
        if lab != IGNORE:
            assert wid not in seen
            seen[wid] = lab
    assert len(seen) == len(page.words)
    assert all(seen[i] == LABEL2ID[w.label] for i, w in enumerate(page.words))
    # chaque token porte la boîte de son mot
    assert all(enc.bboxes[k] == page.words[wid].bbox for k, wid in enumerate(enc.word_ids) if wid is not None)


def test_long_page_is_split_with_overlap(tmp_path):
    tok, _ = _tokenizer(tmp_path)
    page = Page(number=1, width=100, height=100,
                words=[Word(f"mot{i}", (0, 0, 10, 10), "O") for i in range(400)])
    wins = encode_page(tok, page, max_length=128, stride=32)
    assert len(wins) > 1
    covered = {w for e in wins for w in e.word_ids if w is not None}
    assert covered == set(range(400))
