from contextlib import closing

import pytest

from app import app
from database import db

NAME = "Asha Rao"
EMAIL = "asha@example.com"
PASSWORD = "secret-pass"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A test client backed by a temporary database with one user."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_db()
    db.create_user(NAME, EMAIL, PASSWORD)
    return app.test_client()


def login(client, email=EMAIL, password=PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


def is_signed_in(client):
    return "Sign out" in client.get("/").text


def test_login_starts_session(client):
    response = login(client)
    assert response.status_code == 302
    assert response.location == "/profile"

    with client.session_transaction() as session:
        assert dict(session) == {"user_id": db.get_user_by_email(EMAIL)["id"]}


@pytest.mark.parametrize("path", ["/", "/terms", "/privacy"])
def test_navbar_reflects_session(client, path):
    signed_out = client.get(path).text
    assert "Sign in" in signed_out
    assert "Get started" in signed_out
    assert "Sign out" not in signed_out

    login(client)
    signed_in = client.get(path).text
    assert NAME in signed_in
    assert "Sign out" in signed_in
    assert "Sign in" not in signed_in
    assert "Get started" not in signed_in


@pytest.mark.parametrize("email", ["ASHA@Example.com", "  asha@example.com "])
def test_email_case_and_whitespace_ignored(client, email):
    assert login(client, email=email).status_code == 302
    assert is_signed_in(client)


def test_short_password_accepted(client):
    # The demo user's password is below the minimum for new accounts.
    db.create_user("Demo", "demo@example.com", "demo123")
    assert login(client, "demo@example.com", "demo123").status_code == 302


def test_password_is_not_stripped(client):
    db.create_user("Spaced", "spaced@example.com", " spaced pass ")
    assert login(client, "spaced@example.com", "spaced pass").status_code == 401
    assert login(client, "spaced@example.com", " spaced pass ").status_code == 302


@pytest.mark.parametrize("field", ["email", "password"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_or_blank_field_rejected(client, field, value):
    # The test client leaves out fields whose value is None.
    data = {"email": EMAIL, "password": PASSWORD, field: value}
    response = client.post("/login", data={k: v for k, v in data.items() if v is not None})
    assert response.status_code == 400
    assert "Please fill in all fields." in response.text
    assert not is_signed_in(client)


@pytest.mark.parametrize(
    "email, password", [(EMAIL, "wrong-pass"), ("nobody@example.com", PASSWORD)]
)
def test_wrong_credentials_rejected(client, email, password):
    response = login(client, email, password)
    assert response.status_code == 401
    assert "Incorrect email or password." in response.text
    assert not is_signed_in(client)


def test_error_refills_email_but_not_password(client):
    response = login(client, email='"><b>x</b>', password="wrong-pass")
    assert 'value="&#34;&gt;&lt;b&gt;x&lt;/b&gt;"' in response.text
    assert "<b>x</b>" not in response.text
    assert "wrong-pass" not in response.text


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_signed_in_user_redirected_from_auth_pages(client, path):
    login(client)
    data = {"name": "New", "email": "new@example.com", "password": "another-pass"}
    for response in (client.get(path), client.post(path, data=data)):
        assert response.status_code == 302
        assert response.location == "/profile"
    assert db.get_user_by_email("new@example.com") is None


def test_logout_ends_session(client):
    login(client)
    response = client.post("/logout")
    assert response.status_code == 302
    assert response.location == "/"
    assert not is_signed_in(client)


def test_logout_when_signed_out(client):
    assert client.post("/logout").status_code == 302


def test_get_logout_not_allowed(client):
    login(client)
    assert client.get("/logout").status_code == 405
    assert is_signed_in(client)


def test_deleted_user_is_signed_out(client):
    login(client)
    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM users")

    response = client.get("/")
    assert response.status_code == 200
    assert "Sign out" not in response.text
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_name_is_escaped_in_navbar(client):
    db.create_user("<b>Test</b>", "test@example.com", PASSWORD)
    login(client, email="test@example.com")
    page = client.get("/").text
    assert "&lt;b&gt;Test&lt;/b&gt;" in page
    assert "<b>Test</b>" not in page


@pytest.mark.parametrize("path", ["/", "/login", "/register", "/terms", "/privacy"])
def test_public_pages_do_not_need_database(tmp_path, monkeypatch, path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "missing.db")
    assert app.test_client().get(path).status_code == 200
    assert not db.DB_PATH.exists()
