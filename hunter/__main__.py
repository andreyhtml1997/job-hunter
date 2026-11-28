"""Entry point: python -m hunter"""

import logging
import sys
import xml.etree.ElementTree as ET

import requests

from hunter.config import DATA_DIR, load_settings
from hunter.fetch import fetch_text, parse_feed
from hunter.log import setup_logging

log = logging.getLogger("hunter")


def main() -> int:
    settings = load_settings()
    setup_logging(settings.log_level)
    log.info("Feed: %s", settings.search_url)

    try:
        xml_text = fetch_text(settings.search_url, settings.user_agent, settings.request_timeout)
    except requests.RequestException as error:
        log.error("Download failed: %s", error)
        return 1

    # Keep a copy so Day 2 can be developed offline, without hitting the site.
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "last_feed.xml").write_text(xml_text, encoding="utf-8")

    try:
        jobs = parse_feed(xml_text)
    except ET.ParseError as error:
        log.error("Not a valid RSS feed: %s", error)
        return 1

    log.info("Vacancies found: %d", len(jobs))
    for job in jobs:
        log.info("  %s", job["title"])

    if not jobs:
        log.warning("0 vacancies — check SEARCH_URL in the browser")
    return 0


if __name__ == "__main__":  # same idea as `if (require.main === module)`
    sys.exit(main())