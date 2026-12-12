"""
setup_db.py - creates (or updates) all the tables by running schema.sql.

Safe to run more than once: every table uses CREATE TABLE IF NOT EXISTS,
so it never deletes your data.

    python setup_db.py
"""
from __future__ import annotations

from config import BASE_DIR
from db import connect


def main() -> None:
    sql = (BASE_DIR / "schema.sql").read_text(encoding="utf-8")
    conn = connect()
    with conn, conn.cursor() as cur:
        cur.execute(sql)
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' ORDER BY table_name"
        )
        tables = [r[0] for r in cur.fetchall()]
    conn.close()
    print("Database is set up. Tables:")
    for t in tables:
        print("  -", t)


if __name__ == "__main__":
    main()
