"""Step 8: edit an expense.

Written from .claude/specs/08-edit-expense.md, which reuses the validation
rules of .claude/specs/07-add-expense.md.
"""

import re
import shutil
from contextlib import closing
from html import unescape
from html.parser import HTMLParser

import pytest

from app import app
from database import db, queries

PASSWORD = "secret-pass"
MAIN = "asha@example.com"  # owns FOOD and BUS
EMPTY = "new@example.com"  # has no expenses
OTHER = "other@example.com"  # owns THEIRS

# (owner, amount, category, date, description)
SEED = {
    "food": (MAIN, 100.0, "Food", "2020-02-01", "old food"),
    "bus": (MAIN, 300.0, "Transport", "2020-02-10", None),
    "theirs": (OTHER, 75.0, "Bills", "2020-02-05", "private bill"),
}
# Ids in a fresh database, in the order of SEED.
FOOD, BUS, THEIRS = 1, 2, 3
MISSING = 999999

FIELDS = ("amount", "category", "date", "description")
CATEGORIES = [
    "Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other",
]

UPDATED = "Expense updated."
BLANK = "Please fill in the amount, category and date."
BAD_AMOUNT = "Amount must be a number above 0 with up to 2 decimal places."
TOO_BIG = "Amount can't be more than ₹10,000,000."
BAD_CATEGORY = "Please choose a category from the list."
BAD_DATE = "Please enter a valid date."
LONG_DESCRIPTION = "Description can't be longer than 200 characters."
ERRORS = [BLANK, BAD_AMOUNT, TOO_BIG, BAD_CATEGORY, BAD_DATE, LONG_DESCRIPTION]

# Every value differs from FOOD's, so a kept value can't be mistaken for the saved one.
CHANGES = {
    "amount": "250.50",
    "category": "Health",
    "date": "2020-02-15",
    "description": "Dentist",
}


def edit_url(expense_id=FOOD):
    return f"/expenses/{expense_id}/edit"


# ------------------------------------------------------------------ #
# Setup                                                               #
# ------------------------------------------------------------------ #

@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    """Build the starting database once, as password hashing is slow."""
    path = tmp_path_factory.mktemp("edit_expense") / "template.db"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(db, "DB_PATH", path)
        db.init_db()
        ids = {
            email: db.create_user("Test User", email, PASSWORD)
            for email in (MAIN, EMPTY, OTHER)
        }
        created = [
            db.create_expense(ids[owner], *expense)
            for owner, *expense in SEED.values()
        ]
        assert created == [FOOD, BUS, THEIRS]
    return path


@pytest.fixture(autouse=True)
def database(template_db, tmp_path, monkeypatch):
    """Give every test its own copy, away from the development database."""
    path = tmp_path / "test.db"
    shutil.copy(template_db, path)
    monkeypatch.setattr(db, "DB_PATH", path)
    monkeypatch.setitem(app.config, "TESTING", True)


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


def stored(expense_id=FOOD):
    """Return the expense's row as a dict, or None."""
    with closing(db.get_db()) as conn:
        row = conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
    return dict(row) if row else None


def editable(row):
    return tuple(row[name] for name in FIELDS)


def all_expenses():
    with closing(db.get_db()) as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM expenses ORDER BY id")]


def dump_db():
    with closing(db.get_db()) as conn:
        return list(conn.iterdump())


def form_data(**changes):
    """Return a valid submission with changes; None leaves a field out."""
    data = {**CHANGES, **changes}
    return {name: value for name, value in data.items() if value is not None}


def edit(client, expense_id=FOOD, **changes):
    return client.post(edit_url(expense_id), data=form_data(**changes))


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
    assert len(forms) == 1, "Expected one edit expense form"
    return forms[0]


def field(page, name):
    found = [
        node for node in expense_form(page).find_all("input", "select", "textarea")
        if node.attrs.get("name") == name
    ]
    assert len(found) == 1, f"Expected one field named {name}"
    return found[0]


def option_value(option):
    return option.attrs.get("value", option.text)


def value_of(page, name):
    """Return what the field would submit, going by the markup."""
    node = field(page, name)
    if node.tag == "select":
        options = node.find_all("option")
        assert options, "The category list has no options"
        chosen = [o for o in options if "selected" in o.attrs]
        assert len(chosen) <= 1, "Only one category may be selected"
        return option_value(chosen[0] if chosen else options[0])
    return node.attrs.get("value", "")


def links(page, label):
    return [a for a in parse(page).find_all("a") if a.text == label]


def get_page(client, url):
    response = client.get(url)
    assert response.status_code == 200, f"GET {url} gave {response.status_code}"
    return response.text


def stats(page):
    """Return total spent, number of expenses and top category."""
    return re.findall(r'<dd class="profile-stat-value">(.*?)</dd>', page)


def category_totals(page):
    return dict(re.findall(
        r'<span class="profile-category-name">(.*?)</span>\s*'
        r'<span class="profile-category-amount">(.*?)</span>',
        page,
    ))


def table_rows(page):
    """Return the cells of each expense row in the transactions table."""
    return [
        row.find_all("td")
        for body in parse(page).find_all("tbody")
        for row in body.find_all("tr")
    ]


# ------------------------------------------------------------------ #
# get_expense_by_id                                                   #
# ------------------------------------------------------------------ #

class TestGetExpenseById:
    def test_owner_gets_the_matching_expense(self):
        expense = queries.get_expense_by_id(FOOD, user_id())
        assert expense is not None
        assert expense["id"] == FOOD
        assert (
            expense["amount"], expense["category"],
            expense["date"], expense["description"],
        ) == (100.0, "Food", "2020-02-01", "old food")

    def test_missing_description_is_returned_as_none(self):
        assert queries.get_expense_by_id(BUS, user_id())["description"] is None

    @pytest.mark.parametrize("expense_id, email", [
        (FOOD, OTHER),
        (THEIRS, MAIN),
        (FOOD, EMPTY),
        (MISSING, MAIN),
        (0, MAIN),
    ], ids=["my-expense-for-other", "their-expense-for-me", "user-without-expenses",
            "no-such-id", "id-zero"])
    def test_wrong_owner_or_unknown_id_returns_none(self, expense_id, email):
        assert queries.get_expense_by_id(expense_id, user_id(email)) is None

    def test_reading_changes_nothing(self):
        before = dump_db()
        queries.get_expense_by_id(FOOD, user_id())
        assert dump_db() == before


# ------------------------------------------------------------------ #
# update_expense                                                      #
# ------------------------------------------------------------------ #

class TestUpdateExpense:
    def test_owner_can_update_the_amount(self):
        queries.update_expense(
            FOOD, user_id(), 99.0, "Food", "2020-02-01", "old food")
        # stored() uses a new connection, so this also proves the commit.
        assert stored()["amount"] == 99.0

    def test_only_the_editable_columns_of_that_row_change(self):
        before = all_expenses()
        queries.update_expense(
            FOOD, user_id(), 12.5, "Shopping", "2021-03-04", "Socks")
        after = all_expenses()
        assert after[1:] == before[1:], "Other expenses must not change"
        assert after[0] == {
            **before[0], "amount": 12.5, "category": "Shopping",
            "date": "2021-03-04", "description": "Socks",
        }

    def test_none_description_is_stored_as_null(self):
        queries.update_expense(FOOD, user_id(), 100.0, "Food", "2020-02-01", None)
        assert stored()["description"] is None

    @pytest.mark.parametrize("expense_id, email", [
        (FOOD, OTHER),
        (THEIRS, MAIN),
        (MISSING, MAIN),
    ], ids=["my-expense-by-other", "their-expense-by-me", "no-such-id"])
    def test_wrong_owner_or_unknown_id_changes_nothing(self, expense_id, email):
        before = dump_db()
        queries.update_expense(
            expense_id, user_id(email), 99.0, "Other", "2021-01-01", "hijacked")
        assert dump_db() == before


def test_recent_transactions_include_the_expense_id():
    transactions = queries.get_recent_transactions(user_id())
    assert [(t["id"], t["amount"]) for t in transactions] == [
        (BUS, 300.0), (FOOD, 100.0),
    ]


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("expense_id", [FOOD, THEIRS, MISSING],
                         ids=["existing", "another", "missing"])
@pytest.mark.parametrize("method, data", [
    ("GET", None),
    ("POST", CHANGES),
    ("POST", {}),
], ids=["get", "valid-post", "empty-post"])
def test_signed_out_request_redirects_to_login_and_changes_nothing(
        expense_id, method, data):
    before = dump_db()
    response = app.test_client().open(edit_url(expense_id), method=method, data=data)
    assert response.status_code == 302
    assert response.location == "/login"
    assert dump_db() == before


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_session_of_a_deleted_user_is_redirected_to_login(method):
    client = signed_in(MAIN)
    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM users WHERE email = ?", (MAIN,))
    before = dump_db()
    response = client.open(
        edit_url(), method=method, data=CHANGES if method == "POST" else None)
    assert response.status_code == 302
    assert response.location == "/login"
    assert dump_db() == before


# ------------------------------------------------------------------ #
# Missing expenses and ownership                                      #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("expense_id", [THEIRS, MISSING, 0, 10 ** 20],
                         ids=["another-users", "missing", "zero", "too-large-for-sqlite"])
@pytest.mark.parametrize("method, data", [
    ("GET", None),
    ("POST", CHANGES),
    ("POST", {}),
    ("POST", {**CHANGES, "amount": "abc"}),
], ids=["get", "valid-post", "empty-post", "invalid-post"])
def test_expense_the_user_does_not_own_gives_404(client, expense_id, method, data):
    # Invalid data gives 404 too, as the check comes before validation.
    before = dump_db()
    response = client.open(edit_url(expense_id), method=method, data=data)
    assert response.status_code == 404, f"Expected 404, got {response.status_code}"
    assert "private bill" not in response.text, "Another user's data leaked"
    assert dump_db() == before


def test_user_id_in_form_or_query_string_does_not_grant_access(client):
    before = dump_db()
    other = str(user_id(OTHER))
    response = client.post(
        f"{edit_url(THEIRS)}?user_id={other}", data={**CHANGES, "user_id": other})
    assert response.status_code == 404
    assert dump_db() == before


def test_user_id_and_id_in_the_form_are_ignored(client):
    theirs = stored(THEIRS)
    response = client.post(edit_url(), data={
        **CHANGES, "user_id": str(user_id(OTHER)), "id": str(THEIRS),
    })
    assert response.status_code == 302
    assert stored()["user_id"] == user_id(MAIN), "The owner must not change"
    assert stored()["description"] == "Dentist"
    assert stored(THEIRS) == theirs


# ------------------------------------------------------------------ #
# The form                                                            #
# ------------------------------------------------------------------ #

class TestEditForm:
    def test_fields_are_prefilled_with_the_current_values(self, client):
        page = get_page(client, edit_url())
        assert float(value_of(page, "amount")) == 100.0
        assert value_of(page, "category") == "Food"
        assert value_of(page, "date") == "2020-02-01"
        assert value_of(page, "description") == "old food"
        assert not any(error in unescape(page) for error in ERRORS)
        assert UPDATED not in page

    def test_missing_description_is_an_empty_field(self, client):
        page = get_page(client, edit_url(BUS))
        assert value_of(page, "description") == ""
        assert value_of(page, "category") == "Transport"

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_current_category_is_preselected(self, client, category):
        with closing(db.get_db()) as conn, conn:
            conn.execute(
                "UPDATE expenses SET category = ? WHERE id = ?", (category, FOOD))
        page = get_page(client, edit_url())
        selected = [
            option_value(o) for o in field(page, "category").find_all("option")
            if "selected" in o.attrs
        ]
        assert selected == [category]

    def test_category_list_offers_the_seven_categories(self, client):
        options = field(get_page(client, edit_url()), "category").find_all("option")
        # A blank placeholder, as on the add form, is allowed.
        assert [option_value(o) for o in options if option_value(o)] == CATEGORIES

    @pytest.mark.parametrize("expense_id", [FOOD, BUS])
    def test_form_posts_to_this_expense(self, client, expense_id):
        form = expense_form(get_page(client, edit_url(expense_id)))
        assert form.attrs.get("method", "").lower() == "post"
        assert form.attrs.get("action") == edit_url(expense_id)

    def test_field_types_and_browser_checks(self, client):
        page = get_page(client, edit_url())
        amount = field(page, "amount").attrs
        assert amount.get("type") == "number"
        assert amount.get("step") == "0.01"
        assert amount.get("min") == "0.01"
        assert "required" in amount
        assert field(page, "category").tag == "select"
        assert field(page, "date").attrs.get("type") == "date"
        assert "required" in field(page, "date").attrs
        description = field(page, "description").attrs
        assert description.get("type", "text") == "text"
        assert description.get("maxlength") == "200"
        assert "required" not in description

    def test_has_save_changes_button_and_cancel_link(self, client):
        page = get_page(client, edit_url())
        buttons = [
            node for node in expense_form(page).find_all("button", "input")
            if node.attrs.get("type", "submit" if node.tag == "button" else "")
            == "submit"
        ]
        assert [b.text or b.attrs.get("value") for b in buttons] == ["Save Changes"]
        assert [a.attrs.get("href") for a in links(page, "Cancel")] == ["/profile"]

    def test_page_extends_base_without_inline_styles_or_other_currencies(self, client):
        page = get_page(client, edit_url())
        assert "Sign out" in page
        assert "css/style.css" in page
        assert "style=" not in page
        assert "£" not in page and "$" not in page

    def test_opening_the_form_changes_nothing(self, client):
        before = dump_db()
        get_page(client, edit_url())
        assert dump_db() == before

    def test_html_in_a_saved_description_is_escaped(self, client):
        text = '"><script>alert(1)</script>'
        with closing(db.get_db()) as conn, conn:
            conn.execute(
                "UPDATE expenses SET description = ? WHERE id = ?", (text, FOOD))
        page = get_page(client, edit_url())
        assert "<script>alert(1)" not in page
        assert value_of(page, "description") == text

    @pytest.mark.parametrize("template", ["add_expense.html", "edit_expense.html"])
    def test_add_and_edit_forms_share_the_fields(self, template):
        source = app.jinja_env.loader.get_source(app.jinja_env, template)[0]
        assert "_expense_fields.html" in source


@pytest.mark.parametrize("amount", [0.01, 0.5, 100.0, 1234567.89, 10_000_000.0])
def test_saving_the_prefilled_form_unchanged_keeps_the_expense(client, amount):
    with closing(db.get_db()) as conn, conn:
        conn.execute("UPDATE expenses SET amount = ? WHERE id = ?", (amount, FOOD))
    before = all_expenses()

    page = get_page(client, edit_url())
    data = {name: value_of(page, name) for name in FIELDS}
    response = client.post(edit_url(), data=data)

    assert response.status_code == 302, f"The form's own values were rejected: {data}"
    assert all_expenses() == before


def test_saving_an_expense_without_description_unchanged_keeps_null(client):
    before = all_expenses()
    page = get_page(client, edit_url(BUS))
    data = {name: value_of(page, name) for name in FIELDS}
    assert client.post(edit_url(BUS), data=data).status_code == 302
    assert all_expenses() == before


# ------------------------------------------------------------------ #
# Saving                                                              #
# ------------------------------------------------------------------ #

class TestSave:
    def test_valid_post_updates_the_row_in_place_and_redirects(self, client):
        before = all_expenses()
        response = edit(client)
        assert response.status_code == 302
        assert response.location == "/profile"

        after = all_expenses()
        assert len(after) == len(before), "Editing must not add or remove rows"
        assert after[1:] == before[1:], "Other expenses must not change"
        assert after[0] == {
            **before[0], "amount": 250.50, "category": "Health",
            "date": "2020-02-15", "description": "Dentist",
        }

    def test_redirect_is_built_with_url_for(self, client):
        response = client.post(
            edit_url(), data=CHANGES, base_url="http://localhost/spendly/")
        assert response.status_code == 302
        assert response.location == "/spendly/profile"

    def test_flashes_a_success_message(self, client):
        assert edit(client).status_code == 302
        with client.session_transaction() as session:
            assert session.get("_flashes") == [("success", UPDATED)]

    def test_profile_shows_message_once_and_the_new_values(self, client):
        assert edit(client).status_code == 302

        page = get_page(client, "/profile")
        assert page.count(UPDATED) == 1
        assert [cell.text for cell in table_rows(page)[0][:4]] == [
            "15 Feb 2020", "Dentist", "Health", "₹250.50",
        ]
        assert "old food" not in page
        assert stats(page) == ["₹550.50", "2", "Transport"]
        assert category_totals(page) == {"Transport": "₹300.00", "Health": "₹250.50"}

        assert UPDATED not in get_page(client, "/profile"), "Message must not repeat"

    @pytest.mark.parametrize("description", [None, "", "   ", " \t\r\n "],
                             ids=["missing", "empty", "spaces", "mixed-whitespace"])
    def test_blank_description_is_stored_as_null(self, client, description):
        response = edit(client, description=description)
        assert response.status_code == 302
        assert response.location == "/profile"
        assert stored()["description"] is None

    def test_surrounding_whitespace_is_removed_from_every_field(self, client):
        response = edit(
            client,
            amount="  250.50\t",
            category=" Health ",
            date=" 2020-02-15 \n",
            description="  Team  lunch \r\n",
        )
        assert response.status_code == 302
        assert editable(stored()) == (250.50, "Health", "2020-02-15", "Team  lunch")

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_every_listed_category_is_accepted(self, client, category):
        assert edit(client, category=category).status_code == 302
        assert stored()["category"] == category

    @pytest.mark.parametrize("amount", [
        "0.01", "1", "250.5", "10000000", "10000000.00", ".5",
    ])
    def test_valid_amount_is_saved(self, client, amount):
        assert edit(client, amount=amount).status_code == 302
        assert stored()["amount"] == float(amount)

    @pytest.mark.parametrize("day, saved", [
        ("1999-12-31", "1999-12-31"),
        ("2024-02-29", "2024-02-29"),
        ("2099-01-01", "2099-01-01"),
        ("2020-2-5", "2020-02-05"),
    ], ids=["past", "leap-day", "future", "unpadded"])
    def test_valid_date_is_stored_zero_padded(self, client, day, saved):
        assert edit(client, date=day).status_code == 302
        assert stored()["date"] == saved

    @pytest.mark.parametrize("description", ["x" * 200, "₹" * 200],
                             ids=["ascii", "non-ascii"])
    def test_description_of_200_characters_is_accepted(self, client, description):
        assert edit(client, description=description).status_code == 302
        assert stored()["description"] == description

    def test_sql_in_description_is_stored_as_text(self, client):
        text = "x', user_id = 3 WHERE 1=1; DROP TABLE expenses; --"
        others = all_expenses()[1:]
        assert edit(client, description=text).status_code == 302
        assert stored()["description"] == text
        assert stored()["user_id"] == user_id()
        assert all_expenses()[1:] == others


# ------------------------------------------------------------------ #
# Validation                                                          #
# ------------------------------------------------------------------ #

def check_rejection(client, message, **changes):
    before = dump_db()
    data = form_data(**changes)
    response = client.post(edit_url(), data=data)

    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    text = unescape(response.text)
    shown = [error for error in ERRORS if error in text]
    assert shown == [message], f"Expected only {message!r}, got {shown}"
    assert UPDATED not in text
    assert dump_db() == before, "The expense must not change"

    # The submitted values are kept, not replaced by the saved ones.
    for name in FIELDS:
        entered = data.get(name, "").strip()
        if name == "category" and entered not in CATEGORIES:
            # A value outside the list can't be kept, so the choice is blank.
            entered = ""
        assert value_of(response.text, name).strip() == entered, f"{name} was not kept"
    assert expense_form(response.text).attrs.get("action") == edit_url()


@pytest.mark.parametrize("value", [None, "", "   "],
                         ids=["missing", "empty", "spaces"])
@pytest.mark.parametrize("name", ["amount", "category", "date"])
def test_missing_or_blank_required_field_is_rejected(client, name, value):
    check_rejection(client, BLANK, **{name: value})


@pytest.mark.parametrize("amount", [
    "0", "0.00", "-5", "+5", "abc", "1.234", "nan", "inf", "-inf", "1e5",
    "1_000", "1,000", "₹5", ".", "१२३",
])
def test_invalid_amount_is_rejected(client, amount):
    check_rejection(client, BAD_AMOUNT, amount=amount)


@pytest.mark.parametrize("amount", ["10000000.01", "10000001", "9" * 400],
                         ids=["one-paisa-over", "one-rupee-over", "400-digits"])
def test_amount_above_ten_million_is_rejected(client, amount):
    check_rejection(client, TOO_BIG, amount=amount)


@pytest.mark.parametrize("category", [
    "Travel", "food", "Food,Bills", "Food' OR '1'='1", "<script>x</script>",
])
def test_category_outside_the_list_is_rejected(client, category):
    check_rejection(client, BAD_CATEGORY, category=category)


@pytest.mark.parametrize("day", [
    "2026-02-30", "2025-02-29", "2026-13-01", "01/02/2026", "20260201",
    "2026-02-01T00:00:00", "yesterday",
])
def test_invalid_date_is_rejected(client, day):
    check_rejection(client, BAD_DATE, date=day)


@pytest.mark.parametrize("description", ["x" * 201, "₹" * 201, "x" * 5000],
                         ids=["201-ascii", "201-non-ascii", "very-long"])
def test_description_over_200_characters_is_rejected(client, description):
    check_rejection(client, LONG_DESCRIPTION, description=description)


@pytest.mark.parametrize("changes, message", [
    ({"amount": "", "category": "Travel"}, BLANK),
    ({"amount": "abc", "category": "Travel"}, BAD_AMOUNT),
    ({"amount": "10000001", "date": "bad"}, TOO_BIG),
    ({"category": "Travel", "date": "bad"}, BAD_CATEGORY),
    ({"date": "bad", "description": "x" * 201}, BAD_DATE),
])
def test_only_the_first_error_in_order_is_shown(client, changes, message):
    check_rejection(client, message, **changes)


def test_empty_submission_does_not_fall_back_to_the_saved_values(client):
    before = dump_db()
    response = client.post(edit_url(), data={})
    assert response.status_code == 400
    assert BLANK in unescape(response.text)
    for name in FIELDS:
        assert value_of(response.text, name) == "", f"{name} should stay blank"
    assert dump_db() == before


def test_rejected_post_queues_no_success_message(client):
    assert edit(client, amount="abc").status_code == 400
    assert UPDATED not in get_page(client, "/profile")


# ------------------------------------------------------------------ #
# Edit links on the profile page                                      #
# ------------------------------------------------------------------ #

class TestProfileEditLinks:
    def test_table_has_an_actions_column(self, client):
        page = get_page(client, "/profile")
        [head] = parse(page).find_all("thead")
        headers = [th.text for th in head.find_all("th")]
        assert len(headers) == 5
        assert headers[-1] == "Actions"

    def test_each_row_links_to_its_own_expense(self, client):
        rows = table_rows(get_page(client, "/profile"))
        found = [
            (row[3].text, [a.attrs.get("href") for a in row[-1].find_all("a")])
            for row in rows
        ]
        assert found == [
            ("₹300.00", [edit_url(BUS)]),
            ("₹100.00", [edit_url(FOOD)]),
        ]
        assert [a.text for row in rows for a in row[-1].find_all("a")] == [
            "Edit", "Edit",
        ]

    def test_filtered_table_still_links_to_the_right_expense(self, client):
        page = get_page(client, "/profile?date_from=2020-02-01&date_to=2020-02-05")
        assert [a.attrs.get("href") for a in links(page, "Edit")] == [edit_url(FOOD)]

    def test_no_links_to_other_users_expenses(self, client):
        hrefs = [a.attrs.get("href")
                 for a in links(get_page(client, "/profile"), "Edit")]
        assert edit_url(THEIRS) not in hrefs

    def test_user_without_expenses_has_no_edit_links(self):
        assert links(get_page(signed_in(EMPTY), "/profile"), "Edit") == []

    def test_edit_link_opens_the_form_for_that_expense(self, client):
        link = links(get_page(client, "/profile"), "Edit")[0]
        page = get_page(client, link.attrs["href"])
        assert value_of(page, "category") == "Transport"
        assert float(value_of(page, "amount")) == 300.0
