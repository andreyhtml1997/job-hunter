"""Entry point: python -m hunter"""

import json
import logging
import sys
import xml.etree.ElementTree as ET

import requests

from hunter.config import DATA_DIR, load_settings
from hunter.fetch import fetch_text, parse_feed
from hunter.log import setup_logging
from hunter.parse import to_vacancy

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

    # Keep a copy so we can debug parsing offline, without hitting the site.
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "last_feed.xml").write_text(xml_text, encoding="utf-8")

    try:
        items = parse_feed(xml_text)
    except ET.ParseError as error:
        log.error("Not a valid RSS feed: %s", error)
        return 1

    vacancies = []
    for item in items:
        try:
            vacancies.append(to_vacancy(item))
        except Exception:  # one broken item must not stop the whole run
            log.exception("Skipped item: %s", item.get("title"))

    out = DATA_DIR / "vacancies.json"
    # ensure_ascii=False keeps Cyrillic readable; indent=2 like JSON.stringify(x, null, 2)
    out.write_text(json.dumps(vacancies, ensure_ascii=False, indent=2), encoding="utf-8")

    log.info("Vacancies: %d → %s", len(vacancies), out.name)
    for v in vacancies:
        log.info("  %s | %s | %s", v["position"], v["company"], v["salary"] or "—")

    if not vacancies:
        log.warning("0 vacancies — check SEARCH_URL in the browser")
    return 0


if __name__ == "__main__":  # same idea as `if (require.main === module)`
    sys.exit(main())