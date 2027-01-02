"""Queries behind the profile page and the edit form. No Flask imports here."""

from contextlib import closing
from datetime import datetime

from database.db import get_db


def get_user_by_id(user_id):
    """Return the user's name, email and "January 2026" style join date, or None."""
    with closing(get_db()) as conn:
        row = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if row is None:
        return None
    return {
        "name": row["name"],
        "email": row["email"],
        "member_since": f"{datetime.fromisoformat(row['created_at']):%B %Y}",
    }


def _date_condition(date_from, date_to):
    """Return SQL to append to a WHERE clause, and its values.

    Both dates are inclusive "YYYY-MM-DD" strings. Unless both are given, the
    condition is empty and every date matches.
    """
    if date_from and date_to:
        return " AND date BETWEEN ? AND ?", (date_from, date_to)
    return "", ()


def get_recent_transactions(user_id, limit=10, date_from=None, date_to=None):
    """Return the user's latest expenses as dicts, newest first."""
    condition, dates = _date_condition(date_from, date_to)
    with closing(get_db()) as conn:
        rows = conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            "WHERE user_id = ?" + condition + " ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, *dates, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_expense_by_id(expense_id, user_id):
    """Return the expense as a dict, or None if the user has no such expense."""
    with closing(get_db()) as conn:
        try:
            row = conn.execute(
                "SELECT id, amount, category, date, description FROM expenses "
                "WHERE id = ? AND user_id = ?",
                (expense_id, user_id),
            ).fetchone()
        except OverflowError:
            # The id is too large for SQLite, so no expense can have it.
            return None
    return dict(row) if row else None


def update_expense(expense_id, user_id, amount, category, date, description):
    """Update the expense. Return False if the user has no such expense."""
    with closing(get_db()) as conn, conn:
        updated = conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? "
            "WHERE id = ? AND user_id = ?",
            (amount, category, date, description, expense_id, user_id),
        ).rowcount
    return updated > 0


def get_summary_stats(user_id, date_from=None, date_to=None):
    """Return the user's total spent, number of expenses and top category.

    The top category has the highest total, and is "—" without any expenses.
    """
    condition, dates = _date_condition(date_from, date_to)
    with closing(get_db()) as conn:
        # Rounding stops floating-point noise from breaking ties.
        rows = conn.execute(
            "SELECT category, ROUND(SUM(amount), 2) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ?"
            + condition
            + " GROUP BY category ORDER BY total DESC, category",
            (user_id, *dates),
        ).fetchall()
    return {
        "total_spent": sum(row["total"] for row in rows),
        "transaction_count": sum(row["count"] for row in rows),
        "top_category": rows[0]["category"] if rows else "—",
    }


def get_category_breakdown(user_id, date_from=None, date_to=None):
    """Return the user's total and whole-number percentage per category, largest first."""
    condition, dates = _date_condition(date_from, date_to)
    with closing(get_db()) as conn:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ?" + condition + " GROUP BY category "
            # Rounded like get_summary_stats(), so both agree on the top category.
            "ORDER BY ROUND(SUM(amount), 2) DESC, category",
            (user_id, *dates),
        ).fetchall()
    if not rows:
        return []

    total = sum(row["total"] for row in rows)
    categories = [
        {
            "name": row["category"],
            "amount": row["total"],
            "pct": round(row["total"] / total * 100),
        }
        for row in rows
    ]
    # Rounding can miss 100 by a little; the largest category absorbs the difference.
    categories[0]["pct"] += 100 - sum(category["pct"] for category in categories)
    return categories
