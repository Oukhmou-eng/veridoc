"""API minimale d'extraction (sans base de données) pour l'UI VeriDoc.

POST /api/extract?filename=facture.pdf  (corps = octets du fichier)
  -> {filename, kind, verdict, checks, fields}
"""

from __future__ import annotations

import os
import tempfile
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request

from veridoc.agents.extractor import extract_fields
from veridoc.agents.reader import read
from veridoc.agents.verifier import verdict, verify
from veridoc.extraction.infer import Extractor
from veridoc.parsers import SUPPORTED

ROOT = Path(__file__).resolve().parents[2]
MODEL = Path(os.environ.get("VERIDOC_MODEL", ROOT / "runs/extract_v19/best.pt"))
MAX_BYTES = 25 * 1024 * 1024

app = FastAPI(title="VeriDoc API")

_extractor: Extractor | None = None
_lock = threading.Lock()


def get_extractor() -> Extractor:
    global _extractor
    if _extractor is None:
        if not MODEL.exists():
            raise RuntimeError(f"Modèle introuvable : {MODEL}")
        _extractor = Extractor(str(MODEL))
    return _extractor


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "model": str(MODEL), "loaded": _extractor is not None}


@app.post("/api/extract")
async def extract(request: Request, filename: str = Query(...)) -> dict:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(400, f"Format non supporté : {ext or '(sans extension)'}")
    data = await request.body()
    if not data:
        raise HTTPException(400, "Fichier vide")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Fichier trop volumineux (max 25 Mo)")

    tmp = Path(tempfile.gettempdir()) / f"veridoc_{uuid.uuid4().hex}{ext}"
    tmp.write_bytes(data)
    try:
        kind, doc = read(tmp)
        with _lock:
            fields = extract_fields(get_extractor(), doc)
        fdicts = [f.to_dict() for f in fields]
        checks = verify(fdicts)
        return {
            "filename": filename,
            "kind": kind,
            "verdict": verdict(checks),
            "checks": [c.to_dict() for c in checks],
            "fields": fdicts,
        }
    finally:
        tmp.unlink(missing_ok=True)
