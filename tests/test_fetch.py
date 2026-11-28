import xml.etree.ElementTree as ET

import pytest

from hunter.fetch import parse_feed

SAMPLE = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <title>DOU vacancies</title>
  <item>
    <title>AI Engineer в Acme, Київ</title>
    <link>https://jobs.dou.ua/companies/acme/vacancies/1/</link>
  </item>
  <item>
    <title> Python Developer в Beta, Київ </title>
    <link>https://jobs.dou.ua/companies/beta/vacancies/2/</link>
  </item>
</channel></rss>"""


def test_parse_items():
    jobs = parse_feed(SAMPLE)
    assert len(jobs) == 2
    assert jobs[0]["title"] == "AI Engineer в Acme, Київ"
    assert jobs[1]["title"] == "Python Developer в Beta, Київ"  # spaces stripped


def test_empty_feed():
    assert parse_feed("<rss><channel></channel></rss>") == []


def test_broken_xml_raises():
    with pytest.raises(ET.ParseError):
        parse_feed("<html>Access denied</html")