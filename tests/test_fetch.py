import threading
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests
from urllib3.util.retry import RequestHistory

from hunter.fetch import PoliteRetry, fetch_text, make_session, parse_feed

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


# --- Retries: a real tiny web server on 127.0.0.1, no internet needed ---------------


@pytest.fixture
def server():
    """Yields (url, replies, hits). Put status codes into `replies`; the server answers
    with them one by one, then 200 (0 = hang up without answering, like a dropped
    connection). `hits` records what it actually answered."""
    replies: list[int] = []
    hits: list[int] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status = replies.pop(0) if replies else 200
            hits.append(status)
            if status == 0:
                return  # close the socket without a single byte back
            body = "<rss>Київ</rss>".encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep the test output quiet
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)  # port 0 = any free port
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/", replies, hits
    httpd.shutdown()
    httpd.server_close()


def quick_session() -> requests.Session:
    session = make_session("test", backoff=0)  # same policy, no waiting
    session.trust_env = False  # ignore any system proxy for 127.0.0.1
    return session


def test_retries_5xx_then_succeeds(server, caplog):
    url, replies, hits = server
    replies += [503, 502]
    assert fetch_text(quick_session(), url, timeout=5) == "<rss>Київ</rss>"
    assert hits == [503, 502, 200]
    assert "Retry 1/3 after HTTP 503" in caplog.text
    assert "Retry 2/3 after HTTP 502" in caplog.text


def test_gives_up_after_three_retries(server):
    url, replies, hits = server
    replies += [503] * 10
    with pytest.raises(requests.HTTPError, match="503"):
        fetch_text(quick_session(), url, timeout=5)
    assert len(hits) == 4  # 1 try + 3 retries


def test_no_retry_on_404(server):
    url, replies, hits = server
    replies += [404]
    with pytest.raises(requests.HTTPError, match="404"):
        fetch_text(quick_session(), url, timeout=5)
    assert hits == [404]


def test_dropped_connection_is_retried(server, caplog):
    url, replies, hits = server
    replies += [0, 0]
    assert fetch_text(quick_session(), url, timeout=5) == "<rss>Київ</rss>"
    assert hits == [0, 0, 200]
    assert "Retry 2/3 after ('Connection aborted.'" in caplog.text


def test_backoff_waits_2_4_8_seconds():
    failure = RequestHistory("GET", "/", None, 503, None)
    retry = PoliteRetry(total=3, backoff_factor=2)
    waits = [retry.new(history=(failure,) * n).get_backoff_time() for n in range(4)]
    assert waits == [0, 2, 4, 8]  # 0 = before the very first try
