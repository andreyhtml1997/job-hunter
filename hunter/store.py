"""SQLite storage: remember every vacancy, hand out the ones nobody has processed yet.

A vacancy is saved with status "new". It stays "new" until a later step
(LLM score on Day 4, Telegram on Day 6) changes the status, so a crash in the
middle of a run loses nothing: the next run picks the same vacancies up again.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS vacancies (
    id          TEXT PRIMARY KEY,           -- DOU vacancy id, e.g. "381319"
    position    TEXT NOT NULL,
    company     TEXT NOT NULL,
    salary      TEXT,
    cities      TEXT NOT NULL,              -- JSON array: SQLite has no list type
    link        TEXT NOT NULL,
    published   TEXT,                       -- ISO date from the feed
    description TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'new',
    first_seen  TEXT NOT NULL,              -- UTC, when we saved it the first time
    last_seen   TEXT NOT NULL               -- UTC, the last run that still saw it in the feed
);
CREATE INDEX IF NOT EXISTS vacancies_status ON vacancies (status);
"""

# Columns added after Day 3. CREATE TABLE IF NOT EXISTS skips an existing table,
# so an old database gets them via ALTER TABLE (a tiny migration).
LATER_COLUMNS = {
    "score": "INTEGER",        # 0-10 from the LLM (Day 4)
    "deferment": "INTEGER",    # 1 = the vacancy offers mobilization deferment
    "reason": "TEXT",          # why this score, in Russian
    "model": "TEXT",           # which model scored it
    "scored_at": "TEXT",       # UTC
}

# :name placeholders = a prepared statement, like `$1` in node-postgres.
# Never build SQL with f-strings: a quote in a company name would break it (SQL injection).
INSERT = """
INSERT INTO vacancies (id, position, company, salary, cities, link, published, description,
                       first_seen, last_seen)
VALUES (:id, :position, :company, :salary, :cities, :link, :published, :description,
        :now, :now)
ON CONFLICT (id) DO NOTHING
"""

# A vacancy we already know: refresh the text, but keep status and first_seen.
UPDATE = """
UPDATE vacancies
SET position = :position, company = :company, salary = :salary, cities = :cities,
    link = :link, published = :published, description = :description, last_seen = :now
WHERE id = :id
"""


def connect(path: Path | str) -> sqlite3.Connection:
    """Open (or create) the database file and make sure the table exists."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row  # rows behave like dicts: row["company"]
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(vacancies)")}
    with conn:
        for name, sql_type in LATER_COLUMNS.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE vacancies ADD COLUMN {name} {sql_type}")  # names are ours, not user input


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(conn: sqlite3.Connection, vacancies: list[dict], now: str | None = None) -> list[dict]:
    """Insert or refresh vacancies. Returns only the ones seen for the first time."""
    now = now or _now()
    fresh = []
    with conn:  # one transaction: all rows or none, like BEGIN ... COMMIT / ROLLBACK
        for vacancy in vacancies:
            row = {**vacancy, "cities": json.dumps(vacancy["cities"], ensure_ascii=False), "now": now}
            cursor = conn.execute(INSERT, row)
            if cursor.rowcount:  # 1 = inserted, 0 = the id was already there
                fresh.append(vacancy)
            else:
                conn.execute(UPDATE, row)
    return fresh


def _to_dict(row: sqlite3.Row) -> dict:
    vacancy = dict(row)
    vacancy["cities"] = json.loads(vacancy["cities"])
    return vacancy


def pending(conn: sqlite3.Connection) -> list[dict]:
    """Every vacancy no later step has processed yet (status "new"), oldest first."""
    rows = conn.execute(
        "SELECT * FROM vacancies WHERE status = 'new' ORDER BY published, id"
    ).fetchall()
    return [_to_dict(row) for row in rows]


def set_status(conn: sqlite3.Connection, ids: list[str], status: str) -> None:
    """Mark vacancies as processed, e.g. set_status(conn, ["381319"], "scored")."""
    with conn:
        conn.executemany(
            "UPDATE vacancies SET status = ? WHERE id = ?", [(status, id_) for id_ in ids]
        )


def count(conn: sqlite3.Connection) -> int:
    """How many vacancies are stored in total."""
    return conn.execute("SELECT COUNT(*) FROM vacancies").fetchone()[0]


def save_score(conn: sqlite3.Connection, id_: str, score: int, deferment: bool, reason: str,
               model: str, now: str | None = None) -> None:
    """Store the LLM verdict and mark the vacancy as processed ("scored")."""
    with conn:
        conn.execute(
            """UPDATE vacancies SET score = ?, deferment = ?, reason = ?, model = ?,
                   scored_at = ?, status = 'scored'
               WHERE id = ?""",
            (score, int(deferment), reason, model, now or _now(), id_),
        )
