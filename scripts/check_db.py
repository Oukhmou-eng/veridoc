"""Vérifie la connexion à PostgreSQL et l'extension pgvector.

Usage : docker compose up -d   puis   python scripts/check_db.py
"""

from __future__ import annotations

import os

import psycopg


def main() -> None:
    url = os.environ.get("DATABASE_URL", "postgresql://veridoc:veridoc@localhost:5432/veridoc")
    with psycopg.connect(url) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        version = conn.execute("SELECT version()").fetchone()[0]
        ext = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()
        dist = conn.execute("SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector").fetchone()[0]
    print(version.split(",")[0])
    print(f"pgvector {ext[0]}, distance test = {dist}")
    print("OK")


if __name__ == "__main__":
    main()
