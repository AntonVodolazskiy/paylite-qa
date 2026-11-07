"""SQLite storage for PayLite. One file, no ORM: easy to inspect with any SQL client."""

import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.environ.get("PAYLITE_DB", os.path.join(os.path.dirname(__file__), "..", "paylite.db"))

SCHEMA = """
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS accounts;

CREATE TABLE accounts (
    id        INTEGER PRIMARY KEY,
    owner     TEXT    NOT NULL,
    iban      TEXT    NOT NULL UNIQUE,
    currency  TEXT    NOT NULL,
    balance   REAL    NOT NULL
);

CREATE TABLE payments (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    from_account_id  INTEGER NOT NULL REFERENCES accounts(id),
    to_iban          TEXT    NOT NULL,
    amount           TEXT    NOT NULL,
    currency         TEXT    NOT NULL,
    reference        TEXT,
    status           TEXT    NOT NULL,
    reject_reason    TEXT,
    idempotency_key  TEXT UNIQUE,
    request_hash     TEXT,
    created_at       TEXT    NOT NULL
);
"""

SEED_ACCOUNTS = [
    (1, "Anna Kowalska", "PL61109010140000071219812874", "PLN", 5000.00),
    (2, "Max Mueller", "DE89370400440532013000", "EUR", 1200.00),
    (3, "Jan Nowak", "PL60102010260000042270201111", "PLN", 100.00),
]


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def reset():
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO accounts (id, owner, iban, currency, balance) VALUES (?, ?, ?, ?, ?)",
            SEED_ACCOUNTS,
        )
