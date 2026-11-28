"""Settings from .env — like process.env + dotenv in Node."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Project root = folder above this file. Path works on Windows and Linux.
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LOG_DIR = ROOT / "logs"
DB_PATH = DATA_DIR / "hunter.db"  # SQLite: one file, no server to install

load_dotenv(ROOT / ".env")  # does nothing if .env is missing


@dataclass(frozen=True)  # frozen = read-only, like Object.freeze()
class Settings:
    search_url: str
    user_agent: str
    log_level: str
    request_timeout: float


def load_settings() -> Settings:
    search_url = os.getenv("SEARCH_URL")
    if not search_url:
        raise RuntimeError("SEARCH_URL is not set. Copy .env.example to .env.")

    return Settings(
        search_url=search_url,
        user_agent=os.getenv("USER_AGENT", "job-hunter/0.1"),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        request_timeout=float(os.getenv("REQUEST_TIMEOUT", "15")),
    )
