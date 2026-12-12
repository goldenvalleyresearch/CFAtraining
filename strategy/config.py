"""
config.py - every setting the project needs, in one place.

Secrets (API key, database password, SEC email) are read from the .env
file on your laptop. They are never written in the code, so the code is
safe to push to a public GitHub repo.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# The folder this file lives in (the "strategy" folder)
BASE_DIR = Path(__file__).resolve().parent

# Load the .env file that sits next to this file
ENV_FILE = BASE_DIR / ".env"
if not ENV_FILE.exists():
    sys.exit(
        "\nERROR: No .env file found in the strategy folder.\n"
        "Copy .env.example to .env and fill in your values:\n"
        "    copy .env.example .env\n"
    )
load_dotenv(ENV_FILE)


def _setting(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or value.strip() == "":
        sys.exit(f"\nERROR: {name} is missing from your .env file.\n")
    return value.strip()


# ---- SEC ------------------------------------------------------------
SEC_USER_AGENT = _setting("SEC_USER_AGENT")
if "@" not in SEC_USER_AGENT or "your_email@example.com" in SEC_USER_AGENT:
    sys.exit(
        "\nERROR: SEC_USER_AGENT in .env needs your real email address,\n"
        "for example:  SEC_USER_AGENT=Golden Valley Research jake@gmail.com\n"
        "The SEC blocks requests without one.\n"
    )

# The SEC allows at most 10 requests per second. 0.12 seconds between
# requests keeps us safely under that (about 8 per second).
SEC_SECONDS_BETWEEN_REQUESTS = 0.12

SEC_COMPANY_LIST_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
SEC_COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

# ---- Massive (used from Step 4 on) -------------------------------------
MASSIVE_API_KEY = os.getenv("MASSIVE_API_KEY", "").strip()

# ---- PostgreSQL -------------------------------------------------------
PG = {
    "host": _setting("PG_HOST", "localhost"),
    "port": int(_setting("PG_PORT", "5432")),
    "dbname": _setting("PG_DB", "gvr"),
    "user": _setting("PG_USER", "postgres"),
    "password": _setting("PG_PASSWORD"),
}

# ---- Folders ----------------------------------------------------------
RAW_DIR = BASE_DIR / "raw"     # optional copies of SEC files (for debugging)
LOG_DIR = BASE_DIR / "logs"    # data-quality warnings

# Where Step 3 saves the company stories for the website.
# Netlify publishes the "site" folder, so the stories go in site\data\stories\
WEBSITE_STORIES_DIR = BASE_DIR.parent / "site" / "data" / "stories"
