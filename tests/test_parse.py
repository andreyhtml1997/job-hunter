from hunter.parse import html_to_text, parse_title, to_vacancy


def test_title_with_salary():
    assert parse_title("DevOps Engineer в Quantum Defense Tech, $1200–2500, Київ") == {
        "position": "DevOps Engineer",
        "company": "Quantum Defense Tech",
        "salary": "$1200–2500",
        "cities": ["Київ"],
    }


def test_title_nbsp_and_many_cities():
    result = parse_title("Закупівельник в ТОВ \"ДЕНС ЕНЕРДЖІ\", від&nbsp;$1000, Київ, Львів")
    assert result["company"] == 'ТОВ "ДЕНС ЕНЕРДЖІ"'
    assert result["salary"] == "від $1000"
    assert result["cities"] == ["Київ", "Львів"]


def test_title_without_salary():
    result = parse_title("Head of Content Quality в ЛУН, Київ, за кордоном, віддалено")
    assert result["salary"] is None
    assert result["cities"] == ["Київ", "за кордоном", "віддалено"]


def test_title_without_company():
    assert parse_title("Just a title")["position"] == "Just a title"


def test_html_to_text():
    assert html_to_text("<p><b>Acme</b> — product</p><p>Python&nbsp;3</p>") == "Acme — product\nPython 3"


def test_to_vacancy():
    v = to_vacancy({
        "title": "AI Engineer в Acme, Київ",
        "link": "https://jobs.dou.ua/companies/acme/vacancies/381319/?utm_source=jobsrss",
        "description": "<p>Build agents</p>",
        "pub_date": "Fri, 27 Nov 2026 17:28:37 +0200",
    })
    assert v["id"] == "381319"
    assert v["link"] == "https://jobs.dou.ua/companies/acme/vacancies/381319/"
    assert v["published"] == "2026-11-27T17:28:37+02:00"
    assert v["description"] == "Build agents"