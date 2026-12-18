"""Le transformer « layout-aware » de VeriDoc, écrit à la main, initialisé au hasard (from scratch).

Pour chaque token, l'entrée est la somme de :
- l'embedding du token (son identité : « TTC », « ##nec », « 7 »…) ;
- l'embedding de sa position dans la séquence (1D) ;
- six embeddings 2D tirés de sa boîte : x0, y0, x1, y1, largeur, hauteur (chacun un entier 0–1000).

Un encodeur transformer mélange ensuite l'information entre tokens (le mot « TTC » à gauche aide à
comprendre le nombre à droite), puis une couche linéaire prédit l'étiquette de chaque token.

`use_layout=False` retire les embeddings 2D : c'est la baseline « texte seul », qui sert à mesurer
ce que la mise en page apporte.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import torch
from torch import nn

from veridoc.schema import SCALE


@dataclass
class ModelConfig:
    vocab_size: int
    num_labels: int
    hidden: int = 256
    layers: int = 6
    heads: int = 4
    ffn: int = 1024
    max_len: int = 512
    dropout: float = 0.1
    use_layout: bool = True
    pad_id: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


class LayoutEmbeddings(nn.Module):
    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.use_layout = cfg.use_layout
        self.tok = nn.Embedding(cfg.vocab_size, cfg.hidden, padding_idx=cfg.pad_id)
        self.pos = nn.Embedding(cfg.max_len, cfg.hidden)
        if cfg.use_layout:
            # x et y ont chacun leur table ; largeur et hauteur aussi
            self.x = nn.Embedding(SCALE + 1, cfg.hidden)
            self.y = nn.Embedding(SCALE + 1, cfg.hidden)
            self.w = nn.Embedding(SCALE + 1, cfg.hidden)
            self.h = nn.Embedding(SCALE + 1, cfg.hidden)
        self.norm = nn.LayerNorm(cfg.hidden)
        self.drop = nn.Dropout(cfg.dropout)

    def forward(self, input_ids: torch.Tensor, bboxes: torch.Tensor) -> torch.Tensor:
        positions = torch.arange(input_ids.size(1), device=input_ids.device)
        e = self.tok(input_ids) + self.pos(positions)[None]
        if self.use_layout:
            x0, y0, x1, y1 = bboxes.unbind(-1)
            e = e + self.x(x0) + self.y(y0) + self.x(x1) + self.y(y1)
            e = e + self.w((x1 - x0).clamp(0, SCALE)) + self.h((y1 - y0).clamp(0, SCALE))
        return self.drop(self.norm(e))


class LayoutTransformer(nn.Module):
    def __init__(self, cfg: ModelConfig):
        super().__init__()
        self.cfg = cfg
        self.embeddings = LayoutEmbeddings(cfg)
        layer = nn.TransformerEncoderLayer(
            d_model=cfg.hidden, nhead=cfg.heads, dim_feedforward=cfg.ffn, dropout=cfg.dropout,
            activation="gelu", batch_first=True, norm_first=True,  # pre-norm : plus stable from scratch
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=cfg.layers, enable_nested_tensor=False)
        self.final_norm = nn.LayerNorm(cfg.hidden)
        self.classifier = nn.Linear(cfg.hidden, cfg.num_labels)
        # tête de langage masqué (MLM), pour le pré-entraînement : poids partagés avec self.embeddings.tok
        self.mlm_bias = nn.Parameter(torch.zeros(cfg.vocab_size))
        self.apply(self._init)

    @staticmethod
    def _init(m: nn.Module) -> None:
        if isinstance(m, nn.Linear):
            nn.init.normal_(m.weight, std=0.02)
            if m.bias is not None:
                nn.init.zeros_(m.bias)
        elif isinstance(m, nn.Embedding):
            nn.init.normal_(m.weight, std=0.02)
            if m.padding_idx is not None:
                m.weight.data[m.padding_idx].zero_()

    def encode(self, input_ids, bboxes, attention_mask) -> torch.Tensor:
        h = self.embeddings(input_ids, bboxes)
        h = self.encoder(h, src_key_padding_mask=attention_mask == 0)
        return self.final_norm(h)

    def forward(self, input_ids, bboxes, attention_mask) -> torch.Tensor:
        """Renvoie les logits d'étiquettes : (batch, longueur, num_labels)."""
        return self.classifier(self.encode(input_ids, bboxes, attention_mask))

    def mlm_logits(self, input_ids, bboxes, attention_mask) -> torch.Tensor:
        h = self.encode(input_ids, bboxes, attention_mask)
        return h @ self.embeddings.tok.weight.T + self.mlm_bias

    def num_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters())
