# Installation (phase 0) — Windows + WSL2 + RTX 2060

Objectif : PyTorch voit la GPU, Postgres et Redis tournent dans Docker, le test fp16 passe.
Compte 1 à 3 heures la première fois. Si tu es sous Linux natif, saute les étapes 1 à 3.

## 1. Pilote NVIDIA (sous Windows uniquement)

Installe le dernier pilote « Game Ready » ou « Studio » depuis le site NVIDIA.
N'installe **jamais** de pilote NVIDIA dans Ubuntu : WSL réutilise celui de Windows.

## 2. WSL2 + Ubuntu

Dans PowerShell **en administrateur** :

```powershell
wsl --install -d Ubuntu-24.04
```

Redémarre, ouvre « Ubuntu », choisis un nom d'utilisateur, puis vérifie :

```bash
nvidia-smi        # doit afficher la RTX 2060 et 6144MiB
```

## 3. Limiter la mémoire de WSL

Crée `C:\Users\<toi>\.wslconfig` (adapte à ta RAM, en gardant ~4 Go pour Windows) :

```ini
[wsl2]
memory=12GB
swap=8GB
```

Puis dans PowerShell : `wsl --shutdown`, et rouvre Ubuntu.

## 4. Outils de base (dans Ubuntu)

```bash
sudo apt update && sudo apt install -y build-essential git git-lfs curl poppler-utils libgl1
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc
```

Travaille toujours dans `~/` (le disque Linux), **jamais** dans `/mnt/c/...` : c'est plusieurs fois plus lent.

## 5. Le dépôt et l'environnement Python

```bash
cd ~ && git clone <url-de-ton-depot> veridoc && cd veridoc   # ou décompresse l'archive ici
uv python install 3.12
uv venv --python 3.12
source .venv/bin/activate
```

## 6. PyTorch avec CUDA

Va sur https://pytorch.org/get-started/locally/ , choisis Linux / Pip / Python / la version CUDA
proposée, et colle la commande en remplaçant `pip3 install` par `uv pip install`.
Pas besoin d'installer le CUDA Toolkit : la roue PyTorch contient ses bibliothèques CUDA.

## 7. Dépendances du projet

```bash
uv pip install -e ".[data,ml,app,dev]"
```

## 8. Test GPU

```bash
python scripts/check_gpu.py
```

Attendu : le nom de la carte, `bf16 supporté : False`, cinq époques, puis `OK`.

## 9. Docker, Postgres et Redis

1. Installe Docker Desktop sous Windows.
2. Settings > Resources > WSL integration : active Ubuntu-24.04.
3. Dans Ubuntu, à la racine du dépôt :

```bash
cp .env.example .env
docker compose up -d
python scripts/check_db.py     # attendu : version de Postgres, pgvector, puis OK
```

## 10. Éditeur

Installe VS Code sous Windows avec l'extension « WSL », puis dans Ubuntu : `code .`

## Problèmes fréquents

| Symptôme | Cause probable | Solution |
| --- | --- | --- |
| `nvidia-smi` introuvable dans Ubuntu | pilote Windows trop ancien ou WSL1 | mettre à jour le pilote, `wsl --set-version Ubuntu-24.04 2` |
| `torch.cuda.is_available()` = False | PyTorch installé sans CUDA (version CPU) | réinstaller avec la commande CUDA de pytorch.org |
| `docker: command not found` dans Ubuntu | intégration WSL désactivée | étape 9.2 |
| Perte NaN en fp16 | lr trop haut ou pas de GradScaler | baisser le lr, garder `GradScaler` |
| Machine qui rame pendant l'entraînement | Docker + WSL consomment la RAM | `docker compose stop` pendant les gros entraînements |
