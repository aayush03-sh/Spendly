import re
from contextlib import closing

import pytest

from app import app
from database import db, queries

EMPTY_STATS = {"total_spent": 0, "transaction_count": 0, "top_category": "—"}


@pytest.fixture
def demo_id(tmp_path, monkeypatch):
    """The id of the seeded demo user, in a temporary database."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()
    return db.get_user_by_email("demo@spendly.com")["id"]


@pytest.fixture
def new_id(demo_id):
    """The id of a second user, who has no expenses."""
    return db.create_user("Asha Rao", "asha@example.com", "secret-pass")


def add_expenses(user_id, *expenses):
    """Add (amount, category) expenses, all on the same date."""
    with closing(db.get_db()) as conn, conn:
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date) "
            "VALUES (?, ?, ?, '2026-01-01')",
            [(user_id, amount, category) for amount, category in expenses],
        )


def profile_page(email, password):
    client = app.test_client()
    client.post("/login", data={"email": email, "password": password})
    response = client.get("/profile")
    assert response.status_code == 200
    return response.text


def breakdown_rows(page):
    """Return (name, amount, percentage) for each category on the page."""
    return re.findall(
        r'<span class="profile-category-name">(.*?)</span>\s*'
        r'<span class="profile-category-amount">(.*?)</span>\s*'
        r'<span class="profile-category-pct">(.*?)</span>',
        page,
    )


# User details

def test_user_details(demo_id):
    with closing(db.get_db()) as conn, conn:
        conn.execute("UPDATE users SET created_at = '2026-01-09 10:00:00'")
    assert queries.get_user_by_id(demo_id) == {
        "name": "Demo User",
        "email": "demo@spendly.com",
        "member_since": "January 2026",
    }


def test_unknown_user_is_none(demo_id):
    assert queries.get_user_by_id(demo_id + 1) is None


# Summary stats

def test_summary_stats(demo_id):
    stats = queries.get_summary_stats(demo_id)
    assert stats["total_spent"] == pytest.approx(6099.25)
    assert stats["transaction_count"] == 8
    assert stats["top_category"] == "Shopping"


def test_summary_stats_without_expenses(new_id):
    assert queries.get_summary_stats(new_id) == EMPTY_STATS


def test_top_category_tie_goes_to_first_name(new_id):
    add_expenses(new_id, (50, "Transport"), (30, "Food"), (20, "Food"))
    assert queries.get_summary_stats(new_id)["top_category"] == "Food"
    add_expenses(new_id, (50, "Bills"))
    assert queries.get_summary_stats(new_id)["top_category"] == "Bills"


# Transactions

def test_recent_transactions(demo_id):
    transactions = queries.get_recent_transactions(demo_id)
    assert len(transactions) == 8
    assert all(set(t) == {"id", "date", "description", "category", "amount"} for t in transactions)
    dates = [t["date"] for t in transactions]
    assert dates == sorted(dates, reverse=True)


def test_recent_transactions_limit(demo_id, new_id):
    assert len(queries.get_recent_transactions(demo_id, limit=3)) == 3
    add_expenses(new_id, *[(amount, "Food") for amount in range(1, 13)])
    # They share a date, so the ones added last come first.
    amounts = [t["amount"] for t in queries.get_recent_transactions(new_id)]
    assert amounts == list(range(12, 2, -1))


def test_recent_transactions_without_expenses(new_id):
    assert queries.get_recent_transactions(new_id) == []


# Category breakdown

def test_category_breakdown(demo_id):
    breakdown = queries.get_category_breakdown(demo_id)
    # Shopping is 31.1%, raised to 32 so that the total is 100.
    assert [(c["name"], c["pct"]) for c in breakdown] == [
        ("Shopping", 32), ("Bills", 24), ("Food", 19), ("Health", 10),
        ("Entertainment", 8), ("Other", 4), ("Transport", 3),
    ]
    assert breakdown[2]["amount"] == pytest.approx(1181.25)


@pytest.mark.parametrize("amounts, expected", [
    ([10], [100]),
    ([10, 10, 10], [34, 33, 33]),        # rounds to 99, so the first gains 1
    ([56, 146, 146, 652], [64, 15, 15, 6]),  # rounds to 101, so the first loses 1
])
def test_percentages_are_integers_summing_to_100(new_id, amounts, expected):
    add_expenses(new_id, *[(amount, f"Category {i}") for i, amount in enumerate(amounts)])
    percentages = [c["pct"] for c in queries.get_category_breakdown(new_id)]
    assert percentages == expected
    assert all(isinstance(pct, int) for pct in percentages)
    assert sum(percentages) == 100


def test_breakdown_and_stats_agree_on_ties(new_id):
    # 0.1 + 0.2 is slightly more than 0.3 in floating point.
    add_expenses(new_id, (0.1, "Food"), (0.2, "Food"), (0.3, "Bills"))
    assert queries.get_summary_stats(new_id)["top_category"] == "Bills"
    assert queries.get_category_breakdown(new_id)[0]["name"] == "Bills"


def test_category_breakdown_without_expenses(new_id):
    assert queries.get_category_breakdown(new_id) == []


def test_only_own_expenses_are_used(demo_id, new_id):
    add_expenses(new_id, (20, "Travel"))
    assert queries.get_summary_stats(new_id) == {
        "total_spent": 20, "transaction_count": 1, "top_category": "Travel",
    }
    assert [t["category"] for t in queries.get_recent_transactions(new_id)] == ["Travel"]
    assert queries.get_category_breakdown(new_id) == [
        {"name": "Travel", "amount": 20, "pct": 100},
    ]
    assert queries.get_summary_stats(demo_id)["transaction_count"] == 8


# Route

def test_profile_requires_login(demo_id):
    response = app.test_client().get("/profile")
    assert response.status_code == 302
    assert response.location == "/login"


def test_profile_of_demo_user(demo_id):
    page = profile_page("demo@spendly.com", "demo123")
    assert "Demo User" in page
    assert "demo@spendly.com" in page
    assert '<dd class="profile-stat-value">₹6,099.25</dd>' in page
    assert '<dd class="profile-stat-value">8</dd>' in page
    assert '<dd class="profile-stat-value">Shopping</dd>' in page
    rows = breakdown_rows(page)
    assert len(rows) == 7
    assert rows[0] == ("Shopping", "₹1,899.00", "32%")


def test_profile_of_new_user(new_id):
    page = profile_page("asha@example.com", "secret-pass")
    assert '<dd class="profile-stat-value">₹0.00</dd>' in page
    assert '<dd class="profile-stat-value">0</dd>' in page
    assert breakdown_rows(page) == []
    assert "No spending to break down yet." in page
