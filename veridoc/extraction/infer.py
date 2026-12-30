"""Utiliser un modèle entraîné sur un document : champs, valeurs normalisées, confiance, source.

    from veridoc.extraction.infer import Extractor
    ex = Extractor("runs/extract_v7_pretrained/best.pt")
    result = ex.extract(parse_file("facture.pdf"))

Confiance d'un champ = la plus FAIBLE confiance de ses mots : un champ n'est pas plus sûr que son mot le
moins sûr. Ce n'est pas encore une probabilité calibrée : la calibration arrive en phase 5.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

import torch

from veridoc.calibration.temperature import load_temperatures, temperature_for
from veridoc.extraction.data import WindowDataset
from veridoc.extraction.model import LayoutTransformer, ModelConfig
from veridoc.extraction.normalize import normalize
from veridoc.extraction.train import ROOT, predict
from veridoc.labels import GENERIC_FIELDS, LABEL2ID, spans
from veridoc.schema import SCALE, Document
from veridoc.tokenizer.encode import load_tokenizer

_HEAD = re.compile(r"^[-−]?\d{1,3}$")  # « 5 », « 13 », « −16 »
_TAIL = re.compile(r"^\d{3}([.,]\d{1,2})?$")  # « 000,00 », « 765,00 », « 200 »
AMOUNTS = {"SUBTOTAL", "TAX", "TOTAL", "ITEM_PRICE", "ITEM_UNIT_PRICE"}


def join_split_amounts(words, labels: list[str], confs: list[float]) -> list[str]:
    """v13.1 : « 5 765,00 » est lu comme deux mots (espace des milliers). Le modèle étiquette parfois
    « 5 » TOTAL et « 765,00 » SUBTOTAL. Les morceaux d'un même nombre (même ligne, collés) prennent tous
    le champ le plus sûr parmi eux ; si aucun n'est un montant, rien ne change."""
    out = list(labels)
    i = 0
    while i < len(words):
        j = i
        if _HEAD.match(words[i].text):
            j = i
            while (
                j + 1 < len(words) and _TAIL.match(words[j + 1].text) and _same_number(words[j], words[j + 1])
            ):
                j += 1
                if "," in words[j].text or "." in words[j].text:
                    break
        if j > i:
            group = range(i, j + 1)
            amounts = [k for k in group if out[k][2:] in AMOUNTS]
            if amounts:
                best = max(amounts, key=lambda k: confs[k])
                fld = out[best][2:]
                for n, k in enumerate(group):
                    if n == 0:
                        out[k] = (
                            "I-"
                            if k > 0
                            and out[k - 1][2:] == fld
                            and k - 1 not in group
                            and labels[k].startswith("I-")
                            else "B-"
                        ) + fld
                    else:
                        out[k] = "I-" + fld
                if j + 1 < len(out) and out[j + 1].startswith("I-") and out[j + 1][2:] != fld:
                    out[j + 1] = "B-" + out[j + 1][2:]
            i = j + 1
        else:
            i += 1
    return out



JOIN_FIELDS = {"VENDOR_NAME", "VENDOR_ADDRESS", "CUSTOMER_NAME", "CUSTOMER_ADDRESS", "ITEM_DESC"}


def _close_words(a, b) -> bool:
    """Deux mots consécutifs sur la même ligne ou la ligne juste en dessous."""
    ha, hb = max(a.bbox[3] - a.bbox[1], 1), max(b.bbox[3] - b.bbox[1], 1)
    same_line = abs((a.bbox[1] + a.bbox[3]) - (b.bbox[1] + b.bbox[3])) / 2 < 0.6 * max(ha, hb)
    if same_line:
        gap = b.bbox[0] - a.bbox[2]
        return -5 <= gap <= max(ha, hb) * 2.5
    # Ligne suivante proche (adresse ou description sur 2 lignes)
    dy = b.bbox[1] - a.bbox[3]
    return -5 <= dy <= max(ha, hb) * 1.2


def join_split_fields(words, labels: list[str]) -> list[str]:
    """Fusionne deux spans consécutifs du même champ (ex. B-VENDOR_NAME suivi de B-VENDOR_NAME)."""
    out = list(labels)
    for k in range(1, len(out)):
        prev, cur = out[k - 1], out[k]
        if not cur.startswith("B-"):
            continue
        fld = cur[2:]
        if fld in JOIN_FIELDS and prev[2:] == fld and _close_words(words[k - 1], words[k]):
            out[k] = "I-" + fld
    return out


def _same_number(a, b) -> bool:
    """Deux mots sur la même ligne, séparés d'à peu près une espace."""
    ha, hb = a.bbox[3] - a.bbox[1], b.bbox[3] - b.bbox[1]
    same_line = abs((a.bbox[1] + a.bbox[3]) - (b.bbox[1] + b.bbox[3])) / 2 < 0.5 * max(ha, hb, 1)
    gap = b.bbox[0] - a.bbox[2]
    return same_line and -2 <= gap <= max(ha, hb, 1) * 0.9


@dataclass
class ExtractedField:
    name: str
    text: str  # tel qu'écrit dans le document
    value: str | None  # normalisé (date ISO, montant décimal) ; None si la normalisation échoue
    confidence: float
    page: int
    bbox: tuple[int, int, int, int]  # union des boîtes des mots, échelle 0–1000
    word_ids: list[int]
    cells: list[str] | None = None  # Excel : cellules sources
    review_reason: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class Extractor:
    def __init__(self, checkpoint: str | Path, device: str | None = None):
        ckpt = torch.load(checkpoint, map_location="cpu", weights_only=False)
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.model = LayoutTransformer(ModelConfig(**ckpt["model_config"]))
        self.model.load_state_dict(ckpt["model"])
        self.model.to(self.device).eval()
        tok_path = Path(ckpt["tokenizer"])
        self.tok = load_tokenizer(tok_path if tok_path.is_absolute() else ROOT / tok_path)
        self.max_len = ckpt["model_config"]["max_len"]
        # Températures par source (synthétique / réel) écrites par scripts/calibrate.py à côté du checkpoint.
        self.temps = load_temperatures(Path(checkpoint).with_name("calibration.json"))

    def label_words(
        self, doc: Document, invoice_only: bool = True
    ) -> dict[int, tuple[list[str], list[float]]]:
        """Étiquette et confiance de chaque mot, par page (clé = index de page).

        invoice_only=True : KEY/VALUE/HEADER (étiquettes des formulaires XFUND) sont interdites. Sur une
        facture, le modèle doit alors choisir entre un champ facture et O, au lieu de se « réfugier » dans
        KEY/VALUE comme sur FactureRay.
        """
        ds = WindowDataset([doc], self.tok, self.max_len)
        banned = None
        if invoice_only:
            banned = [i for lab, i in LABEL2ID.items() if lab.partition("-")[2] in GENERIC_FIELDS]
        preds = predict(
            self.model, ds, self.device, fp16=self.device.type == "cuda", banned=banned,
            temperature=temperature_for(doc.source, self.temps),
        )
        out = {}
        for p, page in enumerate(doc.pages):
            labels, confs = preds[(0, p)]
            labels = join_split_amounts(page.words, labels, confs)
            out[p] = (join_split_fields(page.words, labels), confs)
        return out

    def extract(self, doc: Document, include_generic: bool = False) -> list[ExtractedField]:
        out = []
        for p_idx, (labels, confs) in self.label_words(doc, invoice_only=not include_generic).items():
            page = doc.pages[p_idx]
            for name, a, b in spans(labels):
                if name in GENERIC_FIELDS and not include_generic:
                    continue
                words = page.words[a:b]
                text = " ".join(w.text for w in words)
                cells = sorted({w.cell for w in words if w.cell}) or None
                out.append(
                    ExtractedField(
                        name=name,
                        text=text,
                        value=normalize(name, text),
                        confidence=round(min(confs[a:b]), 4),
                        page=page.number,
                        bbox=(
                            min(w.bbox[0] for w in words),
                            min(w.bbox[1] for w in words),
                            max(w.bbox[2] for w in words),
                            max(w.bbox[3] for w in words),
                        ),
                        word_ids=list(range(a, b)),
                        cells=cells,
                    )
                )
        return out


def bbox_to_points(bbox, page_w: float, page_h: float) -> tuple[float, float, float, float]:
    """Boîte 0–1000 -> coordonnées réelles de la page (pour surligner dans l'interface)."""
    x0, y0, x1, y1 = bbox
    return (x0 * page_w / SCALE, y0 * page_h / SCALE, x1 * page_w / SCALE, y1 * page_h / SCALE)
