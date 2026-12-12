"""
db.py - connecting to PostgreSQL.

Every script does:
    from db import connect
    conn = connect()
"""
from __future__ import annotations

import sys

import psycopg2

from config import PG


def connect():
    """Open a connection to the local database, with a clear error if it fails."""
    try:
        return psycopg2.connect(**PG)
    except psycopg2.OperationalError as e:
        sys.exit(
            "\nERROR: Could not connect to PostgreSQL.\n"
            f"Tried: host={PG['host']} port={PG['port']} database={PG['dbname']} user={PG['user']}\n"
            "Check that:\n"
            "  1. PostgreSQL is running (Windows: Services app -> postgresql-x64-XX -> Running)\n"
            "  2. The database exists (see README step 4)\n"
            "  3. PG_PASSWORD in .env is right\n"
            f"\nPostgreSQL said: {e}\n"
        )
