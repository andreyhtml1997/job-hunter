"""Entry point: python -m hunter"""

import json
import logging
import sqlite3
import sys
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path

import requests

from hunter import score, store
from hunter.config import DATA_DIR, DB_PATH, PROFILE_PATH, load_settings
from hunter.fetch import fetch_text, make_session, parse_feed
from hunter.log import setup_logging
from hunter.parse import to_vacancy

log = logging.getLogger("hunter")


def write_json(path: Path, data: list[dict]) -> None:
    # ensure_ascii=False keeps Cyrillic readable; indent=2 like JSON.stringify(x, null, 2)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    settings = load_settings()
    setup_logging(settings.log_level)
    log.info("Feed: %s", settings.search_url)

    session = make_session(settings.user_agent)
    try:
        xml_text = fetch_text(session, settings.search_url, settings.request_timeout)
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

    try:
        # closing() = close the file when the block ends, like try/finally { db.close() }
        with closing(store.connect(DB_PATH)) as conn:
            known_before = store.count(conn)
            fresh = store.save(conn, vacancies)
            waiting = len(store.pending(conn))
            report(vacancies, fresh, known_before, waiting)
            return run_scoring(conn, settings)
    except sqlite3.Error as error:
        log.error("Database error (%s): %s", DB_PATH.name, error)
        return 1


def report(vacancies: list[dict], fresh: list[dict], known_before: int, waiting: int) -> None:
    """Write the JSON files and log what this run found."""
    write_json(DATA_DIR / "vacancies.json", vacancies)  # everything in today's feed
    write_json(DATA_DIR / "new.json", fresh)  # only the ones this run saw first

    log.info(
        "Feed: %d | new: %d | already known: %d | waiting for the LLM: %d",
        len(vacancies), len(fresh), len(vacancies) - len(fresh), waiting,
    )
    for v in fresh:
        log.info("  NEW %s | %s | %s", v["position"], v["company"], v["salary"] or "—")

    if not vacancies:
        log.warning("0 vacancies — check SEARCH_URL in the browser")
    elif known_before and len(fresh) == len(vacancies):
        # The feed shows only the latest ~25. If none of them is familiar,
        # older ones scrolled off before we looked: some vacancies were missed.
        log.warning("All %d feed vacancies are new - some may have been missed. Run more often.",
                    len(vacancies))


def run_scoring(conn: sqlite3.Connection, settings) -> int:
    """Day 4: LLM score for every vacancy still waiting."""
    if not settings.anthropic_key:
        log.warning("SC_ANTHROPIC_KEY is empty in .env - LLM scoring skipped")
        return 0
    if not PROFILE_PATH.exists():
        log.error("%s not found - copy profile.example.md and fill it in", PROFILE_PATH.name)
        return 1

    profile = PROFILE_PATH.read_text(encoding="utf-8")
    client = score.make_client(settings.anthropic_key)
    scored, usage = score.score_pending(conn, client, settings.llm_model, profile)

    scored.sort(key=lambda v: v["score"], reverse=True)  # like arr.sort((a, b) => b.score - a.score)
    write_json(DATA_DIR / "scored.json", scored)
    log.info(
        "Scored %d with %s | tokens in %d, cache read %d, cache write %d, out %d | $%.4f",
        len(scored), settings.llm_model, usage.input, usage.cache_read, usage.cache_write,
        usage.output, usage.cost,
    )
    return 0


if __name__ == "__main__":  # same idea as `if (require.main === module)`
    sys.exit(main())
