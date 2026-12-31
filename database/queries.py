"""Read-only queries behind the profile page. No Flask imports here."""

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


def get_recent_transactions(user_id, limit=10):
    """Return the user's latest expenses as dicts, newest first."""
    with closing(get_db()) as conn:
        rows = conn.execute(
            "SELECT date, description, category, amount FROM expenses "
            "WHERE user_id = ? ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_summary_stats(user_id):
    """Return the user's total spent, number of expenses and top category.

    The top category has the highest total, and is "—" without any expenses.
    """
    with closing(get_db()) as conn:
        # Rounding stops floating-point noise from breaking ties.
        rows = conn.execute(
            "SELECT category, ROUND(SUM(amount), 2) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ? "
            "GROUP BY category ORDER BY total DESC, category",
            (user_id,),
        ).fetchall()
    return {
        "total_spent": sum(row["total"] for row in rows),
        "transaction_count": sum(row["count"] for row in rows),
        "top_category": rows[0]["category"] if rows else "—",
    }


def get_category_breakdown(user_id):
    """Return the user's total and whole-number percentage per category, largest first."""
    with closing(get_db()) as conn:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ? GROUP BY category "
            # Rounded like get_summary_stats(), so both agree on the top category.
            "ORDER BY ROUND(SUM(amount), 2) DESC, category",
            (user_id,),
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
