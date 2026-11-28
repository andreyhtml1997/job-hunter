from types import SimpleNamespace

import pytest

from hunter import score, store

PROFILE = "Candidate: AI engineer, Kyiv."


def vacancy(id_: str = "1", description: str = "Build LLM agents in Python.") -> dict:
    return {
        "id": id_, "position": "AI Engineer", "company": "Acme", "salary": "$3000",
        "cities": ["Київ"], "link": f"https://jobs.dou.ua/companies/acme/vacancies/{id_}/",
        "published": "2026-11-27T17:28:37+02:00", "description": description,
    }


def response(text: str, stop_reason: str = "end_turn"):
    """Looks like an Anthropic Message: only the fields our code reads."""
    return SimpleNamespace(
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                              cache_read_input_tokens=800, cache_creation_input_tokens=0),
    )


class FakeClient:
    """Stands in for anthropic.Anthropic: replays prepared answers, records requests."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []
        self.messages = self  # so client.messages.create(...) lands in create() below

    def create(self, **request):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


GOOD = '{"reason": "AI-агенты на Python, бронь есть, $3000.", "deferment": true, "score": 9}'


def test_score_vacancy_parses_strict_json():
    client = FakeClient(response(GOOD))
    result, usage = score.score_vacancy(client, "claude-haiku-5-5", PROFILE, vacancy())
    assert (result.score, result.deferment) == (9, True)
    assert usage.cache_read == 800


def test_request_shape():
    client = FakeClient(response(GOOD))
    score.score_vacancy(client, "claude-haiku-5-5", PROFILE, vacancy())
    request = client.requests[0]
    assert request["model"] == "claude-haiku-5-5"
    assert request["output_config"]["effort"] == "low"
    assert request["output_config"]["format"]["schema"] == score.SCHEMA
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}  # the profile is cached
    assert PROFILE in request["system"][0]["text"]
    assert "Company: Acme" in request["messages"][0]["content"]


def test_score_out_of_range_is_rejected():
    client = FakeClient(response('{"reason": "x", "deferment": true, "score": 12}'))
    with pytest.raises(score.ScoreError):
        score.score_vacancy(client, "claude-haiku-5-5", PROFILE, vacancy())


def test_refusal_is_an_error():
    client = FakeClient(response("", stop_reason="refusal"))
    with pytest.raises(score.ScoreError, match="refusal"):
        score.score_vacancy(client, "claude-haiku-5-5", PROFILE, vacancy())


def test_long_description_is_cut(caplog):
    text = score.build_message(vacancy(description="x" * 20_000))
    assert len(text) < score.MAX_DESCRIPTION + 200
    assert "Description cut" in caplog.text


def test_price_counts_cache_cheaper():
    usage = SimpleNamespace(input_tokens=1_000_000, output_tokens=0,
                            cache_read_input_tokens=1_000_000, cache_creation_input_tokens=0)
    # Haiku 5.5: $0.10 per 1M fresh input, cache read = 0.1x → $0.01
    assert score.price("claude-haiku-5-5", usage).cost == pytest.approx(0.11)


@pytest.fixture
def conn():
    connection = store.connect(":memory:")
    yield connection
    connection.close()


def test_score_pending_saves_and_keeps_failed_as_new(conn):
    store.save(conn, [vacancy("1"), vacancy("2")])
    client = FakeClient(response(GOOD), response("not json"))

    scored, usage = score.score_pending(conn, client, "claude-haiku-5-5", PROFILE)

    assert [v["id"] for v in scored] == ["1"]
    assert usage.requests == 1
    assert [v["id"] for v in store.pending(conn)] == ["2"]  # retried on the next run
    row = conn.execute("SELECT status, score, deferment FROM vacancies WHERE id = '1'").fetchone()
    assert tuple(row) == ("scored", 9, 1)


def test_score_pending_stops_after_failures_in_a_row(conn):
    store.save(conn, [vacancy(str(i)) for i in range(10)])
    client = FakeClient(*[response("broken")] * 10)

    score.score_pending(conn, client, "claude-haiku-5-5", PROFILE)

    assert len(client.requests) == score.MAX_FAILURES_IN_A_ROW  # not 10
    assert len(store.pending(conn)) == 10
