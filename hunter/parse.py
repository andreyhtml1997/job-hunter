"""Turn raw RSS items into clean vacancy records."""

import html
import re
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

# "$1200–2500", "від $1000", "до 50000 грн" — the part of a title that is a salary.
SALARY = re.compile(r"(\$|€|грн|uah|usd)", re.IGNORECASE)
JOB_ID = re.compile(r"/vacancies/(\d+)/")


def clean(text: str) -> str:
    """Decode entities like &nbsp; and collapse whitespace."""
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_title(title: str) -> dict:
    """'DevOps Engineer в Acme, $1200–2500, Київ, Львів' → position, company, salary, cities."""
    title = clean(title)
    # rpartition splits at the LAST " в ", like str.lastIndexOf in JS.
    position, sep, rest = title.rpartition(" в ")
    if not sep:  # no " в " at all — keep the whole title as the position
        return {"position": title, "company": "", "salary": None, "cities": []}

    company, *parts = rest.split(", ")  # like const [company, ...parts] = rest.split(", ")
    salary = next((p for p in parts if SALARY.search(p)), None)  # first match or None
    cities = [p for p in parts if p != salary]
    return {"position": position, "company": company, "salary": salary, "cities": cities}


def html_to_text(raw_html: str) -> str:
    """Vacancy description HTML → plain text for the LLM later."""
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup.find_all(["p", "br", "li", "div", "h1", "h2", "h3", "h4"]):
        tag.insert_after("\n")  # block tags become line breaks; <b>, <a> stay inline
    text = soup.get_text()
    lines = (clean(line) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def to_vacancy(item: dict) -> dict:
    """One RSS item → one vacancy record ready for JSON."""
    link = item["link"].split("?")[0]  # drop ?utm_source=jobsrss
    match = JOB_ID.search(link)
    published = item.get("pub_date")
    return {
        "id": match.group(1) if match else link,
        **parse_title(item["title"]),  # like {...parseTitle(title)} in JS
        "link": link,
        "published": parsedate_to_datetime(published).isoformat() if published else None,
        "description": html_to_text(item.get("description", "")),
    }