"""Day 4: score every new vacancy 0-10 against the candidate profile with Claude.

One request per vacancy. The answer is strict JSON (structured outputs), validated
again on our side. Tokens and the price of every request go to the log.
"""

import logging
import sqlite3
from dataclasses import dataclass

import anthropic
from pydantic import BaseModel, Field, ValidationError

from hunter import store

log = logging.getLogger(__name__)

MAX_DESCRIPTION = 8000  # characters; a longer text is cut, and the log says so
MAX_FAILURES_IN_A_ROW = 3  # e.g. empty balance: no point in sending the other 40 requests

# USD per 1M tokens: (input, output). Cache read = 0.1x input, cache write = 1.25x input.
# Haiku 5.5 costs more on prompts over 100K tokens; ours are ~2K, so one rate is enough.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

RULES = """You score job vacancies for one candidate, using the candidate profile and the
scoring scale in it.

- In Ukrainian vacancies "бронювання" can mean deferment from military mobilization
  (what the candidate needs) or hotel/ticket booking (irrelevant). Set "deferment" to true
  only when the vacancy offers mobilization deferment.
- Judge the role by the actual work in the description, not by words in the title.
- "reason": one or two short sentences in Russian only (even when the vacancy is in
  Ukrainian) - why this score; add the salary if the vacancy names one.

<profile>
{profile}
</profile>"""

# Structured outputs: the API guarantees the reply matches this schema.
# "reason" goes first so the model explains before it picks the number.
SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "deferment": {"type": "boolean"},
        "score": {"type": "integer"},
    },
    "required": ["reason", "deferment", "score"],
    "additionalProperties": False,
}


class Score(BaseModel):  # pydantic ≈ zod in JS: a schema that validates and parses
    reason: str
    deferment: bool
    score: int = Field(ge=0, le=10)  # 0..10, checked by us: the API schema has no ranges


class ScoreError(Exception):
    """The model answered, but not with a usable score."""


@dataclass
class Usage:
    requests: int = 0
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost: float = 0.0

    def add(self, other: "Usage") -> None:
        self.requests += other.requests
        self.input += other.input
        self.output += other.output
        self.cache_read += other.cache_read
        self.cache_write += other.cache_write
        self.cost += other.cost


def make_client(api_key: str) -> anthropic.Anthropic:
    # The SDK retries 429 and 5xx itself, with backoff; 3 retries = our fetch policy.
    return anthropic.Anthropic(api_key=api_key, max_retries=3, timeout=60.0)


def price(model: str, usage) -> Usage:
    """Token counts of one response → Usage with its price in USD."""
    cache_read = usage.cache_read_input_tokens or 0
    cache_write = usage.cache_creation_input_tokens or 0
    rate_in, rate_out = PRICES.get(model, (0.0, 0.0))
    cost = (
        usage.input_tokens * rate_in
        + cache_write * rate_in * 1.25
        + cache_read * rate_in * 0.1
        + usage.output_tokens * rate_out
    ) / 1_000_000
    return Usage(1, usage.input_tokens, usage.output_tokens, cache_read, cache_write, cost)


def build_message(vacancy: dict) -> str:
    """The vacancy as plain text for the model."""
    description = vacancy["description"]
    if len(description) > MAX_DESCRIPTION:
        log.warning("Description cut %d → %d chars: %s", len(description), MAX_DESCRIPTION, vacancy["id"])
        description = description[:MAX_DESCRIPTION]
    return (
        f"Position: {vacancy['position']}\n"
        f"Company: {vacancy['company']}\n"
        f"Salary: {vacancy['salary'] or 'not stated'}\n"
        f"Cities: {', '.join(vacancy['cities']) or 'not stated'}\n\n"
        f"Description:\n{description}"
    )


def score_vacancy(client, model: str, profile: str, vacancy: dict) -> tuple[Score, Usage]:
    """Ask the model for one score. Raises ScoreError if the answer is unusable."""
    response = client.messages.create(
        model=model,
        max_tokens=2048,  # thinking + a short JSON; hitting it is an error, see below
        # Same text in every request → cached after the first one: ~10x cheaper to re-read.
        system=[{"type": "text", "text": RULES.format(profile=profile),
                 "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": build_message(vacancy)}],
        output_config={
            "effort": "low",  # a classification: little thinking needed
            "format": {"type": "json_schema", "schema": SCHEMA},
        },
    )
    usage = price(model, response.usage)
    if response.stop_reason != "end_turn":  # "refusal", "max_tokens", ...
        raise ScoreError(f"stop_reason={response.stop_reason}")
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        return Score.model_validate_json(text), usage  # like zodSchema.parse(JSON.parse(text))
    except ValidationError as error:
        raise ScoreError(f"bad answer {text!r}: {error}") from error


def score_pending(conn: sqlite3.Connection, client, model: str, profile: str,
                  limit: int = 50) -> tuple[list[dict], Usage]:
    """Score every unprocessed vacancy (oldest first, at most `limit`).
    A vacancy that fails stays "new" and is retried on the next run."""
    total = Usage()
    scored = []
    failures = 0
    for vacancy in store.pending(conn)[:limit]:
        try:
            result, usage = score_vacancy(client, model, profile, vacancy)
        except (anthropic.APIError, ScoreError) as error:
            log.error("Score failed for %s: %s", vacancy["id"], error)
            failures += 1
            if failures >= MAX_FAILURES_IN_A_ROW:
                log.error("%d failures in a row - stopping, the rest waits for the next run", failures)
                break
            continue
        failures = 0
        total.add(usage)
        store.save_score(conn, vacancy["id"], result.score, result.deferment, result.reason, model)
        log.info("  %2d/10 %s | %s | %s (in %d, cached %d, out %d, $%.5f)",
                 result.score, vacancy["position"], vacancy["company"], result.reason,
                 usage.input, usage.cache_read, usage.output, usage.cost)
        scored.append({**vacancy, **result.model_dump(), "status": "scored"})
    return scored, total
