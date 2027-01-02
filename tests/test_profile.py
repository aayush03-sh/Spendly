import re
from contextlib import closing

import pytest

from app import app
from database import db

NAME = "asha Rao"
EMAIL = "asha@example.com"
PASSWORD = "secret-pass"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A signed-in test client backed by a temporary database."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.create_user(NAME, EMAIL, PASSWORD)
    return sign_in(EMAIL, PASSWORD)


def sign_in(email, password):
    client = app.test_client()
    client.post("/login", data={"email": email, "password": password})
    return client


def add_expense(amount=10, category="Food", date="2026-01-01", description=None, email=EMAIL):
    with closing(db.get_db()) as conn, conn:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (db.get_user_by_email(email)["id"], amount, category, date, description),
        )


def stats(page):
    """Return the text of the three summary tiles."""
    return re.findall(r'<dd class="profile-stat-value">(.*?)</dd>', page)


def rows(page):
    """Return the cell texts of each expense in the table."""
    body = re.search(r"<tbody>(.*?)</tbody>", page, re.DOTALL)
    return [
        re.findall(r"<td[^>]*>(.*?)</td>", row)
        for row in re.findall(r"<tr>(.*?)</tr>", body[1], re.DOTALL)
    ]


def test_signed_out_visitor_redirected(client):
    response = app.test_client().get("/profile")
    assert response.status_code == 302
    assert response.location == "/login"


def test_deleted_user_redirected(client):
    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM users")
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.location == "/login"


def test_account_details(client):
    with closing(db.get_db()) as conn, conn:
        conn.execute("UPDATE users SET created_at = '2026-03-09 10:00:00'")

    page = client.get("/profile").text
    assert f'<h1 class="profile-name">{NAME}</h1>' in page
    assert EMAIL in page
    assert 'aria-hidden="true">A</span>' in page
    assert "Member since March 2026" in page
    assert db.get_user_by_email(EMAIL)["password_hash"] not in page


def test_navbar_name_links_to_profile(client):
    assert f'<a href="/profile" class="nav-user">{NAME}</a>' in client.get("/").text


def test_demo_user_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.seed_db()
    page = sign_in("demo@spendly.com", "demo123").get("/profile").text
    assert stats(page) == ["₹6,099.25", "8", "Shopping"]
    assert len(rows(page)) == 8


def test_empty_state(client):
    page = client.get("/profile").text
    assert stats(page) == ["₹0.00", "0", "—"]
    assert "No expenses yet." in page
    assert "<table" not in page


def test_latest_ten_expenses_newest_first(client):
    # Added out of order. "c" and "d" share a date, so "d", added later, comes first.
    days = {"h": 8, "a": 1, "c": 3, "d": 3, "k": 11, "b": 2, "e": 5, "g": 7, "f": 6, "j": 10, "i": 9}
    for description, day in days.items():
        add_expense(date=f"2026-01-{day:02}", description=description)

    page = client.get("/profile").text
    assert [row[1] for row in rows(page)] == list("kjihgfedcb")
    assert stats(page)[1] == "11"


def test_expense_formatting(client):
    add_expense(1234.5, "Bills", "2026-12-05")
    [row] = rows(client.get("/profile").text)
    assert row[:4] == ["5 Dec 2026", "—", "Bills", "₹1,234.50"]


def test_other_users_expenses_excluded(client):
    db.create_user("Other", "other@example.com", PASSWORD)
    add_expense(999, "Travel", description="Not mine", email="other@example.com")
    add_expense(20, "Food", description="Mine")

    page = client.get("/profile").text
    assert stats(page) == ["₹20.00", "1", "Food"]
    assert [row[1] for row in rows(page)] == ["Mine"]


def test_top_category_uses_total_then_name(client):
    add_expense(50, "Transport")
    add_expense(30, "Food")
    add_expense(20, "Food")
    assert stats(client.get("/profile").text)[2] == "Food"

    add_expense(1, "Transport")
    assert stats(client.get("/profile").text)[2] == "Transport"


def test_user_text_is_escaped(client):
    db.create_user("<b>Test</b>", "test@example.com", PASSWORD)
    add_expense(category="<i>c</i>", description="<i>d</i>", email="test@example.com")
    page = sign_in("test@example.com", PASSWORD).get("/profile").text
    assert "&lt;b&gt;Test&lt;/b&gt;" in page
    assert "&lt;i&gt;d&lt;/i&gt;" in page
    assert "<b>Test" not in page
    assert "<i>" not in page
