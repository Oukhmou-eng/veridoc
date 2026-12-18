"""Entraînement du tokenizer BPE, from scratch, sur nos propres documents.

Pourquoi un tokenizer maison : aucun poids pré-entraîné, donc pas de vocabulaire emprunté non plus.
Le vocabulaire est appris sur NOS documents français : « TTC », « SIRET », « facture » deviendront
des tokens entiers, et les mots rares seront découpés en morceaux.

Choix importants :
- pas de mise en minuscules : « TOTAL » en majuscules est un indice utile ;
- les accents sont gardés (normalisation NFC seulement) ;
- chaque chiffre est un token séparé : le modèle voit « 1 2 3 4 , 5 6 » et peut apprendre la forme
  d'un montant au lieu de mémoriser des milliers de nombres différents.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path

from tokenizers import Tokenizer, decoders, models, normalizers, pre_tokenizers, trainers

from veridoc.schema import read_jsonl

SPECIAL_TOKENS = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"]
CONTINUATION = "##"  # préfixe des morceaux qui continuent un mot (comme WordPiece)


def iter_words(jsonl_files: Iterable[str | Path], splits: tuple[str, ...] = ("train",)) -> Iterator[str]:
    """Tous les mots des documents des splits demandés. Jamais le test : ce serait une fuite."""
    for path in jsonl_files:
        for doc in read_jsonl(path):
            if doc.split not in splits:
                continue
            for page in doc.pages:
                for w in page.words:
                    yield w.text


def build_empty_tokenizer() -> Tokenizer:
    tok = Tokenizer(models.BPE(unk_token="[UNK]", continuing_subword_prefix=CONTINUATION))
    tok.normalizer = normalizers.NFC()
    tok.pre_tokenizer = pre_tokenizers.Sequence([
        pre_tokenizers.WhitespaceSplit(),
        pre_tokenizers.Punctuation(behavior="isolated"),
        pre_tokenizers.Digits(individual_digits=True),
    ])
    tok.decoder = decoders.WordPiece(prefix=CONTINUATION)
    return tok


def train_tokenizer(words: Iterable[str], vocab_size: int = 16000, min_frequency: int = 2,
                    out_path: str | Path | None = None) -> Tokenizer:
    tok = build_empty_tokenizer()
    trainer = trainers.BpeTrainer(
        vocab_size=vocab_size,
        min_frequency=min_frequency,
        special_tokens=SPECIAL_TOKENS,
        continuing_subword_prefix=CONTINUATION,
        # garantit que chaque caractère français courant existe dans le vocabulaire
        initial_alphabet=list("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                              "0123456789àâäçéèêëîïôöùûüÿœæÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸŒÆ€$£%&@#°§.,;:!?'\"()[]/-+*=_"),
        show_progress=True,
    )
    # un « texte » par mot : les mots viennent déjà découpés par la mise en page
    tok.train_from_iterator(words, trainer=trainer)
    if out_path is not None:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        tok.save(str(out_path))
    return tok
