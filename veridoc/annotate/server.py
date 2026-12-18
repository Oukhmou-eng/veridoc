"""Petit serveur local (bibliothèque standard seulement) pour l'outil d'annotation.

GET  /                 page de l'outil
GET  /api/meta         liste des champs + documents
GET  /api/doc/<nom>    un document (mots, boîtes, étiquettes, image)
POST /api/doc/<nom>    enregistre {labels, split, done}
GET  /images/<fichier> image d'une page
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from veridoc.annotate.store import Store
from veridoc.labels import INVOICE_FIELDS

STATIC = Path(__file__).parent / "static"


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # silence : pas de ligne par requête
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def do_GET(self):  # noqa: N802
            path = unquote(self.path.split("?")[0])
            if path in ("/", "/index.html"):
                self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/meta":
                self._json({"fields": INVOICE_FIELDS, "docs": store.list()})
            elif path.startswith("/api/doc/"):
                stem = path.removeprefix("/api/doc/")
                if not store.exists(stem):
                    return self._json({"error": "inconnu"}, 404)
                self._json(store.load(stem))
            elif path.startswith("/images/"):
                f = (store.images / Path(path).name).resolve()
                if f.parent != store.images.resolve() or not f.exists():
                    return self._send(404, b"", "text/plain")
                self._send(200, f.read_bytes(), "image/png")
            else:
                self._send(404, b"introuvable", "text/plain")

        def do_POST(self):  # noqa: N802
            path = unquote(self.path)
            if not path.startswith("/api/doc/"):
                return self._send(404, b"", "text/plain")
            stem = path.removeprefix("/api/doc/")
            if not store.exists(stem):
                return self._json({"error": "inconnu"}, 404)
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            try:
                store.update(stem, body["labels"], body.get("split", "train"), body.get("done", False))
            except (ValueError, KeyError) as e:
                return self._json({"error": str(e)}, 400)
            self._json({"ok": True, "exported": sum(d["done"] for d in store.list())})

    return Handler


def serve(store: Store, host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(store))
    print(f"Outil d'annotation : http://{host}:{port}   (Ctrl+C pour arrêter)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt.")
