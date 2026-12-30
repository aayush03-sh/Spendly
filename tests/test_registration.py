from contextlib import closing

import pytest
from werkzeug.security import check_password_hash

from app import app
from database import db

VALID = {"name": "Asha Rao", "email": "asha@example.com", "password": "secret-pass"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A test client backed by a fresh, empty database in a temporary folder."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    return app.test_client()


def register(client, **changes):
    return client.post("/register", data={**VALID, **changes})


def users():
    with closing(db.get_db()) as conn:
        return conn.execute("SELECT * FROM users").fetchall()


def test_get_shows_form(client):
    response = client.get("/register")
    assert response.status_code == 200
    assert "Create your account" in response.text


def test_valid_registration_creates_user(client):
    response = register(client)
    assert response.status_code == 302
    assert response.location == "/login?registered=1"

    [user] = users()
    assert user["name"] == VALID["name"]
    assert user["email"] == VALID["email"]
    assert user["password_hash"] != VALID["password"]
    assert check_password_hash(user["password_hash"], VALID["password"])


def test_only_name_and_email_are_stripped(client):
    register(client, name="  Asha Rao ", email=" asha@example.com ", password=" spaced pass ")
    [user] = users()
    assert user["name"] == "Asha Rao"
    assert user["email"] == "asha@example.com"
    assert check_password_hash(user["password_hash"], " spaced pass ")


@pytest.mark.parametrize("field", ["name", "email", "password"])
@pytest.mark.parametrize("value", [None, "", " " * 10])
def test_missing_or_blank_field_rejected(client, field, value):
    # The test client leaves out fields whose value is None.
    data = {k: v for k, v in {**VALID, field: value}.items() if v is not None}
    response = client.post("/register", data=data)
    assert response.status_code == 400
    assert "Please fill in all fields." in response.text
    assert users() == []


@pytest.mark.parametrize(
    "email", ["abc", "a@b", "@example.com", "a@@example.com", "a b@example.com", "a@example."]
)
def test_malformed_email_rejected(client, email):
    response = register(client, email=email)
    assert response.status_code == 400
    assert "Please enter a valid email address." in response.text
    assert users() == []


def test_password_minimum_length(client):
    response = register(client, password="1234567")
    assert response.status_code == 400
    assert "Password must be at least 8 characters." in response.text
    assert users() == []

    assert register(client, password="12345678").status_code == 302


@pytest.mark.parametrize("email", ["asha@example.com", "ASHA@Example.com"])
def test_duplicate_email_rejected(client, email):
    register(client)
    response = register(client, email=email)
    assert response.status_code == 409
    assert "An account with this email already exists." in response.text
    assert len(users()) == 1


def test_error_refills_name_and_email_but_not_password(client):
    response = register(client, name="<b>Test</b>", password="short-1")
    assert 'value="&lt;b&gt;Test&lt;/b&gt;"' in response.text
    assert "<b>Test</b>" not in response.text
    assert 'value="asha@example.com"' in response.text
    assert "short-1" not in response.text


def test_login_notice_only_after_registering(client):
    notice = "Account created. Please sign in."
    assert notice in client.get("/login?registered=1").text
    assert notice not in client.get("/login").text
