"""Download the DOU vacancy feed (RSS) and read the vacancies from it."""

import logging
import xml.etree.ElementTree as ET

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

log = logging.getLogger(__name__)  # __name__ == "hunter.fetch"

# Worth another try: rate limit and server-side trouble. 403/404 will not fix themselves.
RETRY_STATUSES = (429, 500, 502, 503, 504)


class PoliteRetry(Retry):  # like `class PoliteRetry extends Retry` in JS
    """urllib3 Retry with two changes: it also waits before the FIRST retry
    (urllib3 waits 0 s there), and it writes every retry to our log."""

    def get_backoff_time(self) -> float:
        # history = one record per failed try so far. backoff_factor=2 → 2 s, 4 s, 8 s.
        failed = len(self.history)
        if failed == 0:
            return 0.0
        return min(self.backoff_max, self.backoff_factor * 2 ** (failed - 1))

    def sleep(self, response=None) -> None:
        last = self.history[-1]
        reason = last.error or f"HTTP {last.status}"
        log.warning("Retry %d/%d after %s", len(self.history), len(self.history) + self.total, reason)
        super().sleep(response)  # super() = the parent class method, same as in JS


def make_session(user_agent: str, retries: int = 3, backoff: float = 2.0) -> requests.Session:
    """A requests Session that retries timeouts, dropped connections, 429 and 5xx."""
    retry = PoliteRetry(
        total=retries,  # retries, not tries: 3 → up to 4 requests
        backoff_factor=backoff,
        status_forcelist=RETRY_STATUSES,
        allowed_methods=frozenset({"GET"}),
        retry_after_max=60,  # a server's Retry-After header is respected, but at most 1 minute
        raise_on_status=False,  # after the last try, hand back the 5xx so raise_for_status() names it
    )
    session = requests.Session()  # like an axios instance with shared headers and interceptors
    session.headers["User-Agent"] = user_agent
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def fetch_text(session: requests.Session, url: str, timeout: float) -> str:
    """GET a URL and return its text. Raises on network errors and 4xx/5xx after retries."""
    log.debug("GET %s", url)
    response = session.get(url, timeout=timeout)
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
