"""Step 7: add an expense.

Written from .claude/specs/07-add-expense.md.
"""

import re
import shutil
import sqlite3
from calendar import monthrange
from contextlib import closing
from datetime import date
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit

import pytest

from app import app
from database import db

PASSWORD = "secret-pass"
MAIN = "asha@example.com"  # has the fixed expenses below
EMPTY = "new@example.com"  # has no expenses
OTHER = "other@example.com"

URL = "/expenses/add"
FIELDS = ("amount", "category", "date", "description")
CATEGORIES = [
    "Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other",
]
PLACEHOLDER = "Choose a category"

ADDED = "Expense added."
BLANK = "Please fill in the amount, category and date."
BAD_AMOUNT = "Amount must be a number above 0 with up to 2 decimal places."
TOO_BIG = "Amount can't be more than ₹10,000,000."
BAD_CATEGORY = "Please choose a category from the list."
BAD_DATE = "Please enter a valid date."
LONG_DESCRIPTION = "Description can't be longer than 200 characters."
ERRORS = [
    BLANK, BAD_AMOUNT, TOO_BIG, BAD_CATEGORY, BAD_DATE, LONG_DESCRIPTION,
]
DATE_FILTER_ERROR = "Start date must be before end date."

VALID = {
    "amount": "250.50",
    "category": "Food",
    "date": "2020-02-15",
    "description": "Lunch",
}

# (amount, category, date, description)
MAIN_EXPENSES = [
    (100, "Food", "2020-02-01", "old food"),
    (300, "Transport", "2020-02-10", "old bus"),
]


# ------------------------------------------------------------------ #
# Setup                                                               #
# ------------------------------------------------------------------ #

@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    """Build the starting database once, as password hashing is slow."""
    path = tmp_path_factory.mktemp("add_expense") / "template.db"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(db, "DB_PATH", path)
        db.init_db()
        for email in (MAIN, EMPTY, OTHER):
            db.create_user("Test User", email, PASSWORD)
        with closing(db.get_db()) as conn, conn:
            conn.executemany(
                "INSERT INTO expenses (user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                [(user_id(MAIN), *expense) for expense in MAIN_EXPENSES],
            )
    return path


@pytest.fixture(autouse=True)
def database(template_db, tmp_path, monkeypatch):
    """Give every test its own copy, away from the development database."""
    path = tmp_path / "test.db"
    shutil.copy(template_db, path)
    monkeypatch.setattr(db, "DB_PATH", path)


def user_id(email=MAIN):
    return db.get_user_by_email(email)["id"]


def signed_in(email=MAIN):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id(email)
    return client


@pytest.fixture
def client(database):
    return signed_in(MAIN)


def expenses():
    """Return every stored expense, oldest first."""
    with closing(db.get_db()) as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM expenses ORDER BY id")]


def new_expenses():
    return expenses()[len(MAIN_EXPENSES):]


def dump_db():
    with closing(db.get_db()) as conn:
        return list(conn.iterdump())


def form_data(**changes):
    """Return a valid submission with changes; None leaves a field out."""
    data = {**VALID, **changes}
    return {name: value for name, value in data.items() if value is not None}


def add(client, **changes):
    return client.post(URL, data=form_data(**changes))


# ------------------------------------------------------------------ #
# Reading pages                                                       #
# ------------------------------------------------------------------ #

class Node:
    def __init__(self, tag, attrs=(), parent=None):
        self.tag = tag
        self.attrs = {name: value or "" for name, value in attrs}
        self.parent = parent
        self.children = []

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def find_all(self, *tags):
        return [node for node in self.walk() if node.tag in tags]

    @property
    def text(self):
        parts = [c.text if isinstance(c, Node) else c for c in self.children]
        return " ".join("".join(parts).split())

    @property
    def raw_text(self):
        return "".join(c.raw_text if isinstance(c, Node) else c for c in self.children)

    @property
    def classes(self):
        return set(self.attrs.get("class", "").split())


class TreeBuilder(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.current = Node("document")

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in self.VOID:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, attrs, self.current))

    def handle_endtag(self, tag):
        node = self.current
        while node.parent is not None and node.tag != tag:
            node = node.parent
        if node.parent is not None:
            self.current = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


def parse(page):
    builder = TreeBuilder()
    builder.feed(page)
    builder.close()
    return builder.root


def expense_form(page):
    forms = [
        form for form in parse(page).find_all("form")
        if any(n.attrs.get("name") == "amount" for n in form.walk())
    ]
    assert len(forms) == 1, "Expected one add expense form"
    return forms[0]


def field(page, name):
    found = [
        node for node in expense_form(page).find_all("input", "select", "textarea")
        if node.attrs.get("name") == name
    ]
    assert len(found) == 1, f"Expected one field named {name}"
    return found[0]


def selected_option(select):
    options = select.find_all("option")
    assert options, "The category list has no options"
    return next((o for o in options if "selected" in o.attrs), options[0])


def value_of(page, name):
    """Return what the field would submit, going by the markup."""
    node = field(page, name)
    if node.tag == "select":
        option = selected_option(node)
        return option.attrs.get("value", option.text)
    if node.tag == "textarea":
        return node.raw_text.removeprefix("\n")
    return node.attrs.get("value", "")


def assert_category_reset(page):
    assert selected_option(field(page, "category")).text == PLACEHOLDER


def assert_rejected(response, message):
    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    text = unescape(response.text)
    shown = [error for error in ERRORS if error in text]
    assert shown == [message], f"Expected only {message!r}, got {shown}"
    assert text.count(message) == 1, "The error should be shown once"
    assert ADDED not in text


def assert_keeps(page, data):
    for name in FIELDS:
        entered = data.get(name, "").strip()
        if name == "category" and entered not in CATEGORIES:
            assert_category_reset(page)
        else:
            assert value_of(page, name).strip() == entered, f"{name} was not kept"


def get_profile(client, **params):
    url = f"/profile?{urlencode(params)}" if params else "/profile"
    response = client.get(url)
    assert response.status_code == 200
    return response.text


def stats(page):
    """Return total spent, number of expenses and top category."""
    return re.findall(r'<dd class="profile-stat-value">(.*?)</dd>', page)


def rows(page):
    """Return the cell texts of each expense in the table."""
    body = re.search(r"<tbody>(.*?)</tbody>", page, re.DOTALL)
    if body is None:
        return []
    return [
        re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body[1], re.DOTALL)
    ]


def category_totals(page):
    return dict(re.findall(
        r'<span class="profile-category-name">(.*?)</span>\s*'
        r'<span class="profile-category-amount">(.*?)</span>',
        page,
    ))


def element_with_text(page, text):
    """Return the one element that directly holds the text."""
    found = [
        node for node in parse(page).walk()
        if any(isinstance(c, str) and text in c for c in node.children)
    ]
    assert len(found) == 1, f"Expected {text!r} once, found {len(found)}"
    return found[0]


def links(page, label):
    return [a for a in parse(page).find_all("a") if label in a.text]


def css_rules():
    """Return (selector, declarations) for each rule in the stylesheet."""
    with open(f"{app.static_folder}/css/style.css", encoding="utf-8") as file:
        css = re.sub(r"/\*.*?\*/", "", file.read(), flags=re.DOTALL)
    return re.findall(r"([^{}]+)\{([^{}]*)\}", css)


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("method, data", [
    ("GET", None),
    ("POST", VALID),
    ("POST", {}),
    ("POST", {**VALID, "amount": "abc"}),
    ("POST", {**VALID, "user_id": "1"}),
], ids=["get", "valid-post", "empty-post", "invalid-post", "post-with-user-id"])
def test_signed_out_request_redirects_to_login_and_saves_nothing(method, data):
    before = dump_db()
    response = app.test_client().open(URL, method=method, data=data)
    assert response.status_code == 302
    assert response.location == "/login"
    assert dump_db() == before


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_session_of_a_deleted_user_is_redirected_and_saves_nothing(method):
    client = signed_in(EMPTY)
    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM users WHERE email = ?", (EMPTY,))
    before = dump_db()
    response = client.open(URL, method=method, data=VALID if method == "POST" else None)
    assert response.status_code == 302
    assert response.location == "/login"
    assert dump_db() == before


# ------------------------------------------------------------------ #
# The form                                                            #
# ------------------------------------------------------------------ #

def test_add_expense_view_handles_get_and_post():
    rules = [rule for rule in app.url_map.iter_rules() if rule.rule == URL]
    assert {rule.endpoint for rule in rules} == {"add_expense"}
    assert {"GET", "POST"} <= set().union(*(rule.methods for rule in rules))


def test_template_does_not_repeat_the_category_list():
    source = app.jinja_env.loader.get_source(app.jinja_env, "add_expense.html")[0]
    repeated = [name for name in ("Transport", "Entertainment", "Shopping")
                if name in source]
    assert not repeated, f"Categories must be passed in, found {repeated}"

def test_get_renders_form_with_todays_date_and_empty_fields(client):
    before = date.today()
    response = client.get(URL)
    after = date.today()
    assert response.status_code == 200
    page = response.text
    assert value_of(page, "date") in {before.isoformat(), after.isoformat()}
    assert value_of(page, "amount") == ""
    assert value_of(page, "description") == ""
    assert_category_reset(page)
    assert not any(error in unescape(page) for error in ERRORS)
    assert ADDED not in page


def test_category_list_has_the_seven_categories_in_order(client):
    options = field(client.get(URL).text, "category").find_all("option")
    assert options[0].text == PLACEHOLDER
    assert options[0].attrs.get("value") == "", "The placeholder must submit blank"
    assert [o.text for o in options[1:]] == CATEGORIES
    assert [o.attrs.get("value", o.text) for o in options[1:]] == CATEGORIES


def test_form_posts_to_add_expense_and_has_submit_button(client):
    form = expense_form(client.get(URL).text)
    assert form.attrs.get("method", "").lower() == "post"
    assert form.attrs.get("action", "") in ("", URL)
    submits = [
        node for node in form.find_all("button", "input")
        if node.attrs.get("type", "submit" if node.tag == "button" else "") == "submit"
    ]
    assert len(submits) == 1


def test_every_field_has_a_label(client):
    page = client.get(URL).text
    labels = expense_form(page).find_all("label")
    for name in FIELDS:
        node = field(page, name)
        assert any(
            (node.attrs.get("id") and label.attrs.get("for") == node.attrs["id"])
            or node in label.walk()
            for label in labels
        ), f"{name} has no label"


def test_browser_side_conveniences_are_set(client):
    page = client.get(URL).text
    amount = field(page, "amount").attrs
    assert amount.get("type") == "number"
    assert {"required", "min"} <= set(amount)
    assert amount.get("step") == "0.01"
    assert float(amount.get("max", 0)) == 10_000_000
    assert "required" in field(page, "category").attrs
    assert field(page, "date").attrs.get("type") == "date"
    assert "required" in field(page, "date").attrs
    assert field(page, "description").attrs.get("maxlength") == "200"
    assert "required" not in field(page, "description").attrs


def test_form_page_extends_base_and_cancel_goes_to_profile(client):
    page = client.get(URL).text
    assert "Sign out" in page
    assert "css/style.css" in page
    assert [a.attrs.get("href") for a in links(page, "Cancel")] == ["/profile"]
    assert "style=" not in page


def test_form_page_loads_the_double_click_script(client):
    # The button's behaviour itself needs a real browser to check.
    assert "/static/js/add_expense.js" in client.get(URL).text
    assert client.get("/static/js/add_expense.js").status_code == 200


def test_cancel_link_is_built_with_url_for(client):
    response = client.get(URL, base_url="http://localhost/spendly/")
    assert response.status_code == 200
    assert [a.attrs.get("href") for a in links(response.text, "Cancel")] == [
        "/spendly/profile"
    ]


# ------------------------------------------------------------------ #
# Saving                                                              #
# ------------------------------------------------------------------ #

def test_valid_post_saves_the_expense_and_redirects_to_profile(client):
    before = expenses()
    response = add(client)
    assert response.status_code == 302
    assert response.location == "/profile"

    assert expenses()[:-1] == before, "Existing expenses must not change"
    saved = new_expenses()
    assert len(saved) == 1
    assert saved[0]["user_id"] == user_id()
    assert saved[0]["amount"] == 250.50
    assert saved[0]["category"] == "Food"
    assert saved[0]["date"] == "2020-02-15"
    assert saved[0]["description"] == "Lunch"
    assert saved[0]["created_at"]


def test_success_message_shows_once_and_reload_adds_nothing(client):
    response = add(client)
    assert response.status_code == 302
    first = get_profile(client)
    assert first.count(ADDED) == 1
    second = get_profile(client)
    assert ADDED not in second
    assert len(new_expenses()) == 1


def test_new_expense_appears_on_profile_and_raises_totals(client):
    page = get_profile(client)
    assert stats(page)[:2] == ["₹400.00", "2"]
    assert category_totals(page)["Food"] == "₹100.00"

    assert add(client).status_code == 302

    page = get_profile(client)
    assert stats(page) == ["₹650.50", "3", "Food"]
    assert category_totals(page) == {"Food": "₹350.50", "Transport": "₹300.00"}
    assert rows(page)[0][:4] == ["15 Feb 2020", "Lunch", "Food", "₹250.50"]


@pytest.mark.parametrize("category", CATEGORIES)
def test_every_listed_category_is_accepted(client, category):
    assert add(client, category=category).status_code == 302
    assert [e["category"] for e in new_expenses()] == [category]


@pytest.mark.parametrize("amount", [
    "0.01", "1", "250", "250.5", "250.50", "9999999.99", "10000000",
    "10000000.00", ".5", ".50",
])
def test_valid_amount_is_saved(client, amount):
    assert add(client, amount=amount).status_code == 302
    assert [e["amount"] for e in new_expenses()] == [float(amount)]


@pytest.mark.parametrize("day", [
    "1999-12-31", "2024-02-29", "2099-01-01",
])
def test_past_future_and_leap_dates_are_accepted(client, day):
    assert add(client, date=day).status_code == 302
    assert [e["date"] for e in new_expenses()] == [day]


def test_unpadded_date_is_stored_zero_padded(client):
    # The spec reuses Step 6's parse_date() (strptime "%Y-%m-%d", which takes
    # unpadded dates) and stores what it returns, so dates sort as text.
    assert add(client, date="2020-2-5").status_code == 302
    assert [e["date"] for e in new_expenses()] == ["2020-02-05"]


def test_surrounding_whitespace_is_removed_from_every_field(client):
    response = add(
        client,
        amount="  250.50\t",
        category=" Food ",
        date=" 2020-02-15 \n",
        description="  Team  lunch \r\n",
    )
    assert response.status_code == 302
    saved = new_expenses()[0]
    assert (saved["amount"], saved["category"], saved["date"], saved["description"]) == (
        250.50, "Food", "2020-02-15", "Team  lunch",
    )


@pytest.mark.parametrize("description", [None, "", "   ", " \t\r\n "],
                         ids=["missing", "empty", "spaces", "mixed-whitespace"])
def test_blank_description_is_stored_as_null_and_shown_as_dash(description):
    client = signed_in(EMPTY)
    assert add(client, description=description).status_code == 302
    assert [e["description"] for e in new_expenses()] == [None]
    assert rows(get_profile(client))[0][1] == "—"


@pytest.mark.parametrize("description", [
    "x" * 200,
    "₹" * 200,
    "   " + "x" * 200 + "   ",
], ids=["ascii", "non-ascii", "padded"])
def test_description_of_200_characters_is_accepted(client, description):
    assert add(client, description=description).status_code == 302
    assert [e["description"] for e in new_expenses()] == [description.strip()]


def test_sql_in_description_is_stored_as_text(client):
    text = "'); DROP TABLE expenses; --"
    assert add(client, description=text).status_code == 302
    assert len(expenses()) == len(MAIN_EXPENSES) + 1
    assert new_expenses()[0]["description"] == text


def test_html_in_description_is_literal_text_on_profile(client):
    assert add(client, description="<b>Test</b>").status_code == 302
    page = get_profile(client)
    assert "&lt;b&gt;Test&lt;/b&gt;" in page
    assert "<b>Test</b>" not in page


# ------------------------------------------------------------------ #
# Ownership                                                           #
# ------------------------------------------------------------------ #

def test_user_id_in_form_or_url_is_ignored(client):
    other = str(user_id(OTHER))
    response = client.post(f"{URL}?user_id={other}", data={**VALID, "user_id": other})
    assert response.status_code == 302
    assert [e["user_id"] for e in new_expenses()] == [user_id(MAIN)]


def test_added_expense_is_not_on_another_users_profile(client):
    assert add(client, description="private lunch").status_code == 302
    page = get_profile(signed_in(OTHER))
    assert "private lunch" not in page
    assert stats(page)[:2] == ["₹0.00", "0"]
    assert ADDED not in page


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

def check_rejection(client, message, **changes):
    before = dump_db()
    data = form_data(**changes)
    response = client.post(URL, data=data)
    assert_rejected(response, message)
    assert_keeps(response.text, data)
    assert dump_db() == before, "Nothing may be saved"


@pytest.mark.parametrize("value", [None, "", "   ", "\t\r\n"],
                         ids=["missing", "empty", "spaces", "control-whitespace"])
@pytest.mark.parametrize("name", ["amount", "category", "date"])
def test_missing_or_blank_required_field_is_rejected(client, name, value):
    check_rejection(client, BLANK, **{name: value})


def test_empty_submission_is_rejected(client):
    before = dump_db()
    response = client.post(URL, data={})
    assert_rejected(response, BLANK)
    assert value_of(response.text, "date") == "", "Keep the blank date as entered"
    assert dump_db() == before


@pytest.mark.parametrize("amount", [
    "0", "0.00", ".", ".00", "-0", "-5", "-10000001", "+5", "abc", "1.234", "10.000",
    "nan", "NaN", "inf", "-inf", "Infinity", "1e5", "1E5", "1_000", "1,000",
    "₹5", "5 0", "1.2.3", "0x10", "१२३", "１２", "²",
    "<b>5</b>", "1 OR 1=1",
])
def test_invalid_amount_is_rejected(client, amount):
    check_rejection(client, BAD_AMOUNT, amount=amount)


@pytest.mark.parametrize("amount", [
    "10000000.01", "10000001", "99999999999", "9" * 400,
], ids=["one-paisa-over", "one-rupee-over", "large", "400-digits"])
def test_amount_above_ten_million_is_rejected(client, amount):
    check_rejection(client, TOO_BIG, amount=amount)


@pytest.mark.parametrize("category", [
    "Travel", "food", "FOOD", "Food,Bills", "Food' OR '1'='1",
    "<script>x</script>", PLACEHOLDER,
])
def test_category_outside_the_list_is_rejected_and_list_resets(client, category):
    check_rejection(client, BAD_CATEGORY, category=category)


@pytest.mark.parametrize("day", [
    "2026-02-30", "2025-02-29", "2026-13-01", "2026-00-10", "01/02/2026",
    "20260201", "2026-02-01T00:00:00", "yesterday",
    "2026-02-01' OR '1'='1",
])
def test_invalid_date_is_rejected(client, day):
    check_rejection(client, BAD_DATE, date=day)


@pytest.mark.parametrize("description", [
    "x" * 201, "₹" * 201, "x" * 5000,
], ids=["201-ascii", "201-non-ascii", "very-long"])
def test_description_over_200_characters_is_rejected(client, description):
    check_rejection(client, LONG_DESCRIPTION, description=description)


LONG = "x" * 201


@pytest.mark.parametrize("changes, message", [
    # Blank fields come before everything else.
    ({"amount": "", "category": "Travel"}, BLANK),
    ({"date": "", "amount": "abc"}, BLANK),
    ({"date": "", "amount": "10000001"}, BLANK),
    ({"category": "", "date": "bad"}, BLANK),
    ({"amount": " ", "description": LONG}, BLANK),
    # Then the amount's form, then its size.
    ({"amount": "10000000.001"}, BAD_AMOUNT),
    ({"amount": "abc", "category": "Travel"}, BAD_AMOUNT),
    ({"amount": "0", "date": "bad"}, BAD_AMOUNT),
    ({"amount": "-1", "description": LONG}, BAD_AMOUNT),
    ({"amount": "10000001", "category": "Travel"}, TOO_BIG),
    ({"amount": "10000001", "date": "bad"}, TOO_BIG),
    ({"amount": "10000001", "description": LONG}, TOO_BIG),
    # Then category, date and description.
    ({"category": "Travel", "date": "bad"}, BAD_CATEGORY),
    ({"category": "Travel", "description": LONG}, BAD_CATEGORY),
    ({"date": "bad", "description": LONG}, BAD_DATE),
    ({"amount": "abc", "category": "Travel", "date": "bad", "description": LONG},
     BAD_AMOUNT),
])
def test_only_the_first_error_in_order_is_shown(client, changes, message):
    check_rejection(client, message, **changes)


def test_kept_values_are_escaped_in_the_form(client):
    text = '"></textarea><script>alert(1)</script>'
    response = add(client, amount="abc", description=text)
    assert_rejected(response, BAD_AMOUNT)
    assert "<script>alert(1)" not in response.text
    assert value_of(response.text, "description") == text


def test_rejected_post_queues_no_success_message(client):
    assert add(client, amount="abc").status_code == 400
    assert ADDED not in get_profile(client)


# ------------------------------------------------------------------ #
# Profile page                                                        #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("email, params", [
    (MAIN, {}),
    (EMPTY, {}),
    (MAIN, {"date_from": "2018-01-01", "date_to": "2018-12-31"}),
    (MAIN, {"date_from": "2020-03-01", "date_to": "2020-02-01"}),
], ids=["with-expenses", "no-expenses", "empty-range", "reversed-range"])
def test_profile_always_has_an_add_expense_link(email, params):
    page = get_profile(signed_in(email), **params)
    assert [a.attrs.get("href") for a in links(page, "Add expense")] == [URL]


def test_add_expense_link_is_built_with_url_for(client):
    response = client.get("/profile", base_url="http://localhost/spendly/")
    assert response.status_code == 200
    assert [a.attrs.get("href") for a in links(response.text, "Add expense")] == [
        f"/spendly{URL}"
    ]


def test_success_message_is_at_the_top_of_the_page(client):
    assert add(client).status_code == 302
    page = get_profile(client)
    assert 0 <= page.find(ADDED) < page.index('class="profile-name"')


def test_success_style_differs_from_the_error_and_uses_css_variables(client):
    assert add(client).status_code == 302
    node = element_with_text(get_profile(client), ADDED)
    assert node.classes, "The success message needs a class to style it"
    assert "profile-filter-error" not in node.classes

    used = [
        (selector.strip(), declarations)
        for selector, declarations in css_rules()
        if any(re.search(rf"\.{re.escape(c)}(?![\w-])", selector) for c in node.classes)
    ]
    assert used, f"No CSS rule for {node.classes}"
    for selector, declarations in used:
        hardcoded = re.search(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|hsl)a?\(", declarations)
        assert not hardcoded, f"{selector} hardcodes a color: {hardcoded[0]}"


def test_success_message_and_add_link_have_no_inline_style(client):
    assert add(client).status_code == 302
    page = get_profile(client)
    assert "style" not in element_with_text(page, ADDED).attrs
    [link] = links(page, "Add expense")
    assert "style" not in link.attrs


def assert_date_error_in_its_place(page):
    node = element_with_text(page, DATE_FILTER_ERROR)
    assert "profile-filter-error" in node.classes
    assert "profile-filter" in node.parent.classes, "It belongs in the filter card"
    position = page.index(DATE_FILTER_ERROR)
    assert page.index('class="profile-name"') < position < page.index("This Month")


def test_date_filter_error_keeps_its_place_and_style(client):
    page = get_profile(client, date_from="2020-03-01", date_to="2020-02-01")
    assert_date_error_in_its_place(page)
    assert ADDED not in page


def test_success_message_and_date_error_are_told_apart(client):
    assert add(client).status_code == 302
    page = get_profile(client, date_from="2020-03-01", date_to="2020-02-01")
    assert_date_error_in_its_place(page)
    success = element_with_text(page, ADDED)
    assert "profile-filter-error" not in success.classes
    assert page.index(ADDED) < page.index('class="profile-name"')


# ------------------------------------------------------------------ #
# Date filter                                                         #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("day, shown", [
    ("2020-02-29", False),
    ("2020-03-01", True),
    ("2020-03-31", True),
    ("2020-04-01", False),
])
def test_added_expense_obeys_the_date_filter(client, day, shown):
    assert add(client, date=day, description="filtered").status_code == 302
    page = get_profile(client, date_from="2020-03-01", date_to="2020-03-31")
    assert ("filtered" in [row[1] for row in rows(page)]) is shown
    assert stats(page)[:2] == (["₹250.50", "1"] if shown else ["₹0.00", "0"])
    assert category_totals(page) == ({"Food": "₹250.50"} if shown else {})


def test_upcoming_bill_at_month_end_is_shown_by_this_month(client):
    today = date.today()
    month_end = today.replace(day=monthrange(today.year, today.month)[1])
    response = add(client, date=month_end.isoformat(), description="upcoming bill")
    assert response.status_code == 302

    [link] = links(get_profile(client), "This Month")
    response = client.get(link.attrs["href"])
    assert response.status_code == 200
    assert "upcoming bill" in [row[1] for row in rows(response.text)]


# ------------------------------------------------------------------ #
# Database helpers                                                    #
# ------------------------------------------------------------------ #

def test_categories_are_defined_in_display_order():
    assert list(db.CATEGORIES) == CATEGORIES


def test_categories_match_those_of_the_sample_expenses():
    assert {sample[2] for sample in db.SAMPLE_EXPENSES} == set(db.CATEGORIES)


def test_expenses_table_is_unchanged_and_does_not_restrict_categories():
    with closing(db.get_db()) as conn, conn:
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(expenses)")]
        # Categories are checked in Python, so the table itself accepts any.
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
            (user_id(), 1, "Travel", "2026-01-01"),
        )
    assert columns == [
        "id", "user_id", "amount", "category", "date", "description", "created_at",
    ]


def test_create_expense_closes_its_connection(monkeypatch):
    owner = user_id()
    real_get_db = db.get_db
    opened = []

    def tracking_get_db():
        opened.append(real_get_db())
        return opened[-1]

    monkeypatch.setattr(db, "get_db", tracking_get_db)
    db.create_expense(owner, 10, "Food", "2026-01-01")

    assert opened, "create_expense() should connect through get_db()"
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")


def test_create_expense_commits_and_returns_the_new_id():
    first = db.create_expense(user_id(), 12.5, "Bills", "2026-01-02", "Power")
    second = db.create_expense(user_id(), 3, "Other", "2026-01-03")
    assert first != second

    # expenses() reads on a new connection, so only committed rows appear.
    saved = {e["id"]: e for e in new_expenses()}
    assert set(saved) == {first, second}
    assert (
        saved[first]["user_id"], saved[first]["amount"], saved[first]["category"],
        saved[first]["date"], saved[first]["description"],
    ) == (user_id(), 12.5, "Bills", "2026-01-02", "Power")
    assert saved[second]["description"] is None


def test_create_expense_rejects_an_unknown_user():
    before = dump_db()
    with pytest.raises(sqlite3.IntegrityError):
        db.create_expense(999999, 10, "Food", "2026-01-01")
    assert dump_db() == before
