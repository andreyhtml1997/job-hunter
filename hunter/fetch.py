"""Download the DOU vacancy feed (RSS) and read the vacancies from it."""

import logging
import xml.etree.ElementTree as ET

import requests

log = logging.getLogger(__name__)  # __name__ == "hunter.fetch"


def fetch_text(url: str, user_agent: str, timeout: float) -> str:
    """GET a URL and return its text. Raises on network errors and 4xx/5xx."""
    log.debug("GET %s", url)
    response = requests.get(url, headers={"User-Agent": user_agent}, timeout=timeout)
    response.raise_for_status()  # fetch() does NOT do this for you; requests doesn't either
    # No charset in headers → requests assumes Latin-1 and Cyrillic breaks. Detect it instead.
    if not response.encoding or response.encoding.lower() == "iso-8859-1":
        response.encoding = response.apparent_encoding
    log.info("HTTP %s, %d KB", response.status_code, len(response.content) // 1024)
    return response.text


def parse_feed(xml_text: str) -> list[dict]:
    """Every <item> in the RSS feed → {"title", "link", "description", "pub_date"}."""
    root = ET.fromstring(xml_text)  # like new DOMParser().parseFromString(xml, "text/xml")
    return [
        {
            "title": (item.findtext("title") or "").strip(),
            "link": (item.findtext("link") or "").strip(),
            "description": item.findtext("description") or "",
            "pub_date": item.findtext("pubDate"),
        }
        for item in root.iter("item")  # list comprehension ≈ array.map()
    ]