import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).resolve().parent.parent / "expense_tracker.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount      REAL NOT NULL CHECK (amount > 0),
    category    TEXT NOT NULL,
    date        TEXT NOT NULL,
    description TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# (day of month, amount in rupees, category, description)
SAMPLE_EXPENSES = [
    (1, 1450.00, "Bills", "Electricity bill"),
    (3, 320.50, "Food", "Lunch with friends"),
    (5, 180.00, "Transport", "Metro card top-up"),
    (8, 640.00, "Health", "Pharmacy"),
    (11, 499.00, "Entertainment", "Movie tickets"),
    (15, 1899.00, "Shopping", "Running shoes"),
    (18, 860.75, "Food", "Weekly groceries"),
    (21, 250.00, "Other", "Birthday gift"),
]


def get_db():
    """Return a connection to the database. The caller must close it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # SQLite leaves foreign keys off by default, and the setting is per connection.
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create any tables that don't exist yet."""
    with closing(get_db()) as conn:
        conn.executescript(SCHEMA)


def seed_db():
    """Insert a demo user and sample expenses, unless there are users already."""
    # "with conn" commits or rolls back but doesn't close, hence closing().
    with closing(get_db()) as conn, conn:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return

        user_id = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
        ).lastrowid

        # Dates fall in the current month, capped at today so none are in the future.
        today = date.today()
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (user_id, amount, category,
                 today.replace(day=min(day, today.day)).isoformat(), description)
                for day, amount, category, description in SAMPLE_EXPENSES
            ],
        )


def create_user(name, email, password):
    """Insert a user and return their id.

    Raises sqlite3.IntegrityError if the email is already registered.
    """
    with closing(get_db()) as conn, conn:
        return conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, generate_password_hash(password)),
        ).lastrowid


def get_user_by_email(email):
    """Return the user's row, or None. Letter case is ignored."""
    with closing(get_db()) as conn:
        return conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def get_user_by_id(user_id):
    """Return the user's row, or None."""
    with closing(get_db()) as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def get_expense_summary(user_id):
    """Return the user's total spent, number of expenses and top category.

    The top category has the highest total, and is None without any expenses.
    """
    with closing(get_db()) as conn:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ? "
            "GROUP BY category ORDER BY total DESC, category",
            (user_id,),
        ).fetchall()
    return {
        "total": sum(row["total"] for row in rows),
        "count": sum(row["count"] for row in rows),
        "top_category": rows[0]["category"] if rows else None,
    }


def get_recent_expenses(user_id, limit=5):
    """Return the user's latest expenses, newest first."""
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT date, description, category, amount FROM expenses "
            "WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
