import pytest

from hunter import store


def vacancy(id_: str, **changes) -> dict:
    """A vacancy as parse.to_vacancy() returns it; override any field by keyword."""
    return {
        "id": id_,
        "position": "AI Engineer",
        "company": "Acme",
        "salary": None,
        "cities": ["Київ", "віддалено"],
        "link": f"https://jobs.dou.ua/companies/acme/vacancies/{id_}/",
        "published": "2026-11-27T17:28:37+02:00",
        "description": "Build agents",
        **changes,
    }


@pytest.fixture
def conn():
    # ":memory:" = a fresh database in RAM for each test, nothing on disk.
    connection = store.connect(":memory:")
    yield connection  # the test runs here, like beforeEach/afterEach around it
    connection.close()


def test_save_returns_only_fresh(conn):
    assert [v["id"] for v in store.save(conn, [vacancy("1"), vacancy("2")])] == ["1", "2"]
    assert [v["id"] for v in store.save(conn, [vacancy("2"), vacancy("3")])] == ["3"]
    assert store.count(conn) == 3


def test_same_id_twice_in_one_feed(conn):
    assert len(store.save(conn, [vacancy("1"), vacancy("1")])) == 1
    assert store.count(conn) == 1


def test_update_keeps_status_and_first_seen(conn):
    store.save(conn, [vacancy("1")], now="2026-11-28T08:00:00+00:00")
    store.set_status(conn, ["1"], "scored")

    fresh = store.save(conn, [vacancy("1", salary="$3000")], now="2026-11-28T10:00:00+00:00")

    assert fresh == []  # an edit does not make it new again
    row = conn.execute("SELECT * FROM vacancies WHERE id = '1'").fetchone()
    assert row["salary"] == "$3000"
    assert row["status"] == "scored"
    assert row["first_seen"] == "2026-11-28T08:00:00+00:00"
    assert row["last_seen"] == "2026-11-28T10:00:00+00:00"


def test_pending_skips_processed(conn):
    store.save(conn, [vacancy("1"), vacancy("2"), vacancy("3")])
    store.set_status(conn, ["1", "3"], "sent")
    assert [v["id"] for v in store.pending(conn)] == ["2"]


def test_pending_returns_cities_as_list(conn):
    store.save(conn, [vacancy("1")])
    [v] = store.pending(conn)  # like const [v] = ...
    assert v["cities"] == ["Київ", "віддалено"]
    assert v["status"] == "new"


def test_quotes_in_text_are_safe(conn):
    tricky = vacancy("1", company="ТОВ \"ДЕНС\"'); DROP TABLE vacancies; --")
    store.save(conn, [tricky])
    assert store.pending(conn)[0]["company"] == tricky["company"]


def test_database_survives_reopen(tmp_path):
    path = tmp_path / "hunter.db"  # tmp_path = a temporary folder pytest deletes afterwards
    first = store.connect(path)
    store.save(first, [vacancy("1")])
    first.close()

    second = store.connect(path)
    assert store.save(second, [vacancy("1")]) == []
    assert store.count(second) == 1
    second.close()
