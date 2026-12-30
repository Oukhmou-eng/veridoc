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
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request

from veridoc.agents.extractor import extract_fields
from veridoc.agents.reader import read
from veridoc.agents.verifier import verdict, verify
from veridoc.extraction.infer import Extractor
from veridoc.extraction.routing import SPECIALISTS, model_label, second_model, select_model
from veridoc.parsers import SUPPORTED

MODEL = os.environ.get("VERIDOC_MODEL", "auto")
MAX_BYTES = 25 * 1024 * 1024

app = FastAPI(title="VeriDoc API")

_extractors: dict[Path, Extractor] = {}
_lock = threading.Lock()


def get_extractor(path: Path) -> Extractor:
    if path not in _extractors:
        if not path.is_file():
            raise HTTPException(503, "Modèle d'extraction indisponible.")
        _extractors[path] = Extractor(str(path))
    return _extractors[path]


@app.get("/api/health")
def health() -> dict:
    paths = {kind: select_model(kind, MODEL) for kind in SPECIALISTS}
    return {"ok": all(p.is_file() for p in paths.values()), "model": MODEL,
            "loaded": bool(_extractors), "routes": {k: model_label(p) for k, p in paths.items()}}


@app.post("/api/extract")
async def extract(request: Request, filename: str = Query(...),
                  model: Literal["auto", "v19"] = "auto") -> dict:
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
        mode = MODEL if model == "auto" else model
        path = select_model(kind, mode)
        secondary = second_model(path, mode)
        with _lock:
            fields = extract_fields(get_extractor(path), doc, secondary)
        fdicts = [f.to_dict() for f in fields]
        checks = verify(fdicts)
        return {
            "filename": filename,
            "kind": kind,
            "model": model_label(path),
            "secondary_model": model_label(secondary) if secondary and any(
                f.review_reason == "seconde lecture" for f in fields) else None,
            "verdict": verdict(checks),
            "checks": [c.to_dict() for c in checks],
            "fields": fdicts,
        }
    finally:
        tmp.unlink(missing_ok=True)
