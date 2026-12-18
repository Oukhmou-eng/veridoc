"""Les deux petits réseaux de l'OCR, entraînés from scratch.

- `Recognizer` (CRNN) : image d'un segment de texte (hauteur 32 px) -> une prédiction de caractère toutes
  les 4 colonnes de pixels -> CTC. Une couche convolutive voit la forme des lettres, deux LSTM
  bidirectionnelles lisent la suite (« 1 234,50 » se lit mieux en contexte). ≈ 4 M paramètres.
- `Detector` (petit U-Net) : page entière (côté long 1024 px) -> carte « ici il y a du texte » à la
  moitié de la résolution. Chaque tache = un segment de ligne. ≈ 2 M paramètres.
"""

from __future__ import annotations

import torch
from torch import nn

from veridoc.ocr.charset import N_CLASSES

REC_HEIGHT = 32
REC_STRIDE = 4  # une prédiction toutes les 4 colonnes


def _conv(i: int, o: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))


class Recognizer(nn.Module):
    def __init__(self, hidden: int = 256):
        super().__init__()
        self.cnn = nn.Sequential(
            _conv(1, 64),
            nn.MaxPool2d(2),  # 16 x W/2
            _conv(64, 128),
            nn.MaxPool2d(2),  # 8 x W/4
            _conv(128, 256),
            _conv(256, 256),
            nn.MaxPool2d((2, 1)),  # 4 x W/4
            _conv(256, 256),
            _conv(256, 256),
            nn.MaxPool2d((2, 1)),  # 2 x W/4
            nn.Conv2d(256, 256, (2, 1), bias=False),
            nn.BatchNorm2d(256),
            nn.ReLU(inplace=True),  # 1 x W/4
        )
        self.rnn = nn.LSTM(256, hidden, num_layers=2, bidirectional=True, batch_first=True, dropout=0.1)
        self.head = nn.Linear(2 * hidden, N_CLASSES)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x : (B, 1, 32, W), valeurs 0–1 (texte foncé = 0). Renvoie (B, W/4, N_CLASSES) en logits."""
        f = self.cnn(x).squeeze(2).transpose(1, 2)  # (B, T, 256)
        f, _ = self.rnn(f)
        return self.head(f)


class _Up(nn.Module):
    def __init__(self, i: int, skip: int, o: int):
        super().__init__()
        self.up = nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False)
        self.conv = nn.Sequential(_conv(i + skip, o), _conv(o, o))

    def forward(self, x, s):
        return self.conv(torch.cat([self.up(x), s], 1))


class Detector(nn.Module):
    def __init__(self, c: tuple[int, ...] = (16, 32, 64, 128, 192)):
        super().__init__()
        self.e0 = nn.Sequential(_conv(1, c[0]), _conv(c[0], c[0]))  # 1/1
        self.e1 = nn.Sequential(nn.MaxPool2d(2), _conv(c[0], c[1]), _conv(c[1], c[1]))  # 1/2
        self.e2 = nn.Sequential(nn.MaxPool2d(2), _conv(c[1], c[2]), _conv(c[2], c[2]))  # 1/4
        self.e3 = nn.Sequential(nn.MaxPool2d(2), _conv(c[2], c[3]), _conv(c[3], c[3]))  # 1/8
        self.e4 = nn.Sequential(nn.MaxPool2d(2), _conv(c[3], c[4]), _conv(c[4], c[4]))  # 1/16
        self.d3 = _Up(c[4], c[3], c[3])
        self.d2 = _Up(c[3], c[2], c[2])
        self.d1 = _Up(c[2], c[1], c[1])
        self.head = nn.Conv2d(c[1], 1, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """x : (B, 1, H, W) avec H, W multiples de 16. Renvoie (B, 1, H/2, W/2) en logits."""
        s0 = self.e0(x)
        s1 = self.e1(s0)
        s2 = self.e2(s1)
        s3 = self.e3(s2)
        x = self.e4(s3)
        x = self.d3(x, s3)
        x = self.d2(x, s2)
        x = self.d1(x, s1)
        return self.head(x)
