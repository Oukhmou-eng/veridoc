# VeriDoc

VeriDoc transforme des documents (PDF, Word, Excel, images de factures) en données structurées fiables.
Chaque valeur extraite est reliée à sa source (page + zone surlignée) et porte un score de confiance
calibré. Les cas douteux passent par une validation humaine, et les corrections réentraînent le modèle.

Les modèles d'extraction et d'OCR sont entraînés **from scratch**, sans poids pré-entraînés.

> État : phase 1 (données). Les documents cibles sont **en français**.

## Démarrage rapide

```bash
# installation pas à pas (Windows/WSL2) : docs/INSTALL_WSL2.md ; sous Fedora : dnf au lieu d'apt
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -e ".[data,ml,app,dev]"     # + PyTorch CUDA depuis pytorch.org
python scripts/check_gpu.py                # test GPU fp16
docker compose up -d && python scripts/check_db.py

# données françaises (prioritaires)
python scripts/download_data.py --only xfund-fr      # 199 formulaires réels en français
python scripts/generate_invoices.py --n 20           # factures françaises synthétiques (essai)
python scripts/generate_invoices.py --n 10000        # jeu d'entraînement principal

# données anglaises (bonus)
python scripts/download_data.py --limit 20           # essai rapide
python scripts/download_data.py                      # tout
python scripts/data_stats.py data/processed/*.jsonl
python scripts/visualize.py data/processed/cord_train.jsonl --n 5   # images dans runs/viz/

pytest -q

# utiliser le modèle
python scripts/extract.py ma_facture.pdf        # aussi .docx et .xlsx (--via-pdf : LibreOffice)
python scripts/eval_office.py --n 100           # Word / Excel comparés au PDF
```

## Le format commun

Tout document devient une liste de pages ; chaque page contient des mots avec leur boîte
`(x0, y0, x1, y1)` normalisée sur 0–1000 et une étiquette BIO (`B-TOTAL`, `I-VENDOR_NAME`, `O`…).
Voir `veridoc/schema.py` et `veridoc/labels.py`. Un document = une ligne JSON dans `data/processed/*.jsonl`.

| Jeu | Source | Étiquettes d'origine → VeriDoc |
| --- | --- | --- |
| Factures FR synthétiques | `scripts/generate_invoices.py` | toutes les étiquettes de facture, sans annotation manuelle |
| XFUND (français) | GitHub `doc-analysis/XFUND` | HEADER, QUESTION → KEY, ANSWER → VALUE |
| SROIE | `darentang/sroie` | COMPANY → VENDOR_NAME, ADDRESS → VENDOR_ADDRESS, DATE, TOTAL |
| CORD | `naver-clova-ix/cord-v2` | menu.nm → ITEM_DESC, menu.cnt → ITEM_QTY, menu.price → ITEM_PRICE, sub_total.* → SUBTOTAL / TAX, total.total_price → TOTAL |
| FUNSD | `nielsr/funsd` | HEADER, QUESTION → KEY, ANSWER → VALUE |

Les jeux de test officiels ne servent jamais à l'entraînement ni au réglage. Les factures
synthétiques sont réparties en train / test **par gabarit** de mise en page, pour que le test
mesure la généralisation à des mises en page jamais vues.

## Structure

```
veridoc/            package Python
  schema.py         format commun (Document, Page, Word, Field)
  labels.py         schéma d'étiquettes unique + correspondances
  datasets/         convertisseurs XFUND-fr, SROIE, CORD, FUNSD
  synth/            générateur de factures françaises
  parsers/          pdf_digital.py (pdfplumber)
  viz.py            visualiseur de boîtes
  tokenizer/ extraction/ ocr/ calibration/ agents/ api/ worker/ db/   (phases suivantes)
scripts/            check_gpu, check_db, download_data, generate_invoices, data_stats, visualize
tests/              pytest
data/               données (ignorées par git)
docs/               guide d'installation
```

## Choix du LLM (agents et questions en langage naturel)

Seule cette partie utilise un modèle non entraîné par nous : entraîner un LLM est hors de portée
d'une RTX 2060. Par défaut, une API (variable `LLM_PROVIDER=api`), pour garder les 6 Go de la GPU
libres pour nos propres modèles. Le code passera par une interface unique, donc un modèle local via
Ollama pourra la remplacer sans rien changer d'autre.

## Licence

Apache-2.0. Vérifie la licence de chaque jeu de données avant de redistribuer données ou modèles.
