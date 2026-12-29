import sqlite3
from contextlib import closing
from datetime import date

import pytest
from werkzeug.security import check_password_hash

from database import db


@pytest.fixture
def conn(tmp_path, monkeypatch):
    """A connection to a fresh, empty database in a temporary folder."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    with closing(db.get_db()) as connection:
        yield connection


def add_user(conn, email="a@example.com"):
    return conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        ("A", email, "hash"),
    ).lastrowid


def add_expense(conn, user_id, amount=10):
    conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
        (user_id, amount, "Food", "2026-01-01"),
    )


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_get_db_configures_connection(conn):
    assert conn.execute("SELECT 1 AS one").fetchone()["one"] == 1
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_init_db_twice_keeps_data(conn):
    add_user(conn)
    conn.commit()
    db.init_db()
    assert count(conn, "users") == 1


def test_seed_db_twice_inserts_once(conn):
    db.seed_db()
    db.seed_db()
    assert count(conn, "users") == 1
    assert count(conn, "expenses") == 8


def test_seed_db_hashes_password(conn):
    db.seed_db()
    stored = conn.execute("SELECT password_hash FROM users").fetchone()["password_hash"]
    assert stored != "demo123"
    assert check_password_hash(stored, "demo123")


def test_seed_db_dates_are_this_month_and_not_future(conn):
    db.seed_db()
    today = date.today()
    for row in conn.execute("SELECT date FROM expenses"):
        assert today.replace(day=1) <= date.fromisoformat(row["date"]) <= today


@pytest.mark.parametrize("email", ["a@example.com", "A@Example.com"])
def test_duplicate_email_rejected(conn, email):
    add_user(conn)
    with pytest.raises(sqlite3.IntegrityError):
        add_user(conn, email)


def test_unknown_user_rejected(conn):
    with pytest.raises(sqlite3.IntegrityError):
        add_expense(conn, user_id=999)


@pytest.mark.parametrize("amount", [0, -5])
def test_non_positive_amount_rejected(conn, amount):
    user_id = add_user(conn)
    with pytest.raises(sqlite3.IntegrityError):
        add_expense(conn, user_id, amount)


def test_deleting_user_deletes_expenses(conn):
    user_id = add_user(conn)
    add_expense(conn, user_id)
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    assert count(conn, "expenses") == 0
