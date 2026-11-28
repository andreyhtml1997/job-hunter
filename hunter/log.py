"""Logging to the console and to logs/hunter.log."""

import logging
from logging.handlers import RotatingFileHandler

from hunter.config import LOG_DIR

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: str = "INFO") -> None:
    LOG_DIR.mkdir(exist_ok=True)

    # File rotates at 1 MB and keeps 3 old copies, so it never grows forever.
    file_handler = RotatingFileHandler(
        LOG_DIR / "hunter.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    console_handler = logging.StreamHandler()

    logging.basicConfig(
        level=level,
        format=FORMAT,
        handlers=[console_handler, file_handler],
    )
