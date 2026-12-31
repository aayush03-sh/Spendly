"""Step 6: date filter on the profile page.

Written from .claude/specs/06-date-filter-profile.md.
"""

import re
import shutil
from contextlib import closing
from datetime import date, timedelta
from html import unescape
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

import app as app_module
from app import app
from database import db, queries

PASSWORD = "secret-pass"
MAIN = "asha@example.com"  # has the fixed expenses below
EMPTY = "new@example.com"  # has no expenses
OTHER = "other@example.com"  # spends inside the same dates as MAIN

DATE_ERROR = "Start date must be before end date."
PERIOD_EMPTY = "No expenses in this period."
PRESETS = ["This Month", "Last 3 Months", "Last 6 Months", "All Time"]

# A fixed range in the past, so these results never depend on today's date.
FEBRUARY = {"date_from": "2020-02-01", "date_to": "2020-02-29"}

# The app's "today" in every test, unless a test sets another day.
TODAY = "2026-03-15"

# (today, preset, first day, last day), including short months and year ends
PRESET_WINDOWS = [
    ("2026-03-15", "This Month", "2026-03-01", "2026-03-31"),
    ("2026-03-15", "Last 3 Months", "2025-12-15", "2026-03-15"),
    ("2026-03-15", "Last 6 Months", "2025-09-15", "2026-03-15"),
    ("2024-02-10", "This Month", "2024-02-01", "2024-02-29"),
    ("2026-05-31", "Last 3 Months", "2026-02-28", "2026-05-31"),
    ("2024-08-31", "Last 6 Months", "2024-02-29", "2024-08-31"),
    ("2026-12-31", "This Month", "2026-12-01", "2026-12-31"),
    ("2026-12-31", "Last 3 Months", "2026-09-30", "2026-12-31"),
    ("2026-12-31", "Last 6 Months", "2026-06-30", "2026-12-31"),
]

# (amount, category, date, description)
MAIN_EXPENSES = [
    (100, "Bills", "2020-01-31", "day before"),
    (200, "Food", "2020-02-01", "on start"),
    (300, "Transport", "2020-02-15", "middle"),
    (500, "Food", "2020-02-29", "on end"),
    (1000, "Shopping", "2020-03-01", "day after"),
]


# ------------------------------------------------------------------ #
# Setup                                                               #
# ------------------------------------------------------------------ #

def add_expenses(email, expenses):
    user_id = db.get_user_by_email(email)["id"]
    with closing(db.get_db()) as conn, conn:
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [(user_id, *expense) for expense in expenses],
        )


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    """Build the starting database once, as password hashing is slow."""
    path = tmp_path_factory.mktemp("date_filter") / "template.db"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(db, "DB_PATH", path)
        db.init_db()
        for email in (MAIN, EMPTY, OTHER):
            db.create_user("Test User", email, PASSWORD)
        add_expenses(MAIN, MAIN_EXPENSES)
        add_expenses(OTHER, [(9999, "Travel", "2020-02-10", "not mine")])
    return path


@pytest.fixture(autouse=True)
def database(template_db, tmp_path, monkeypatch):
    """Give every test its own copy, away from the development database."""
    path = tmp_path / "test.db"
    shutil.copy(template_db, path)
    monkeypatch.setattr(db, "DB_PATH", path)


def set_today(monkeypatch, day):
    """Make the app see a fixed date, so results don't depend on the real one."""
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(day)

    monkeypatch.setattr(app_module, "date", FixedDate)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    set_today(monkeypatch, TODAY)


def signed_in(email):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = db.get_user_by_email(email)["id"]
    return client


@pytest.fixture
def client(database):
    return signed_in(MAIN)


def user_id(email=MAIN):
    return db.get_user_by_email(email)["id"]


def dump_db():
    with closing(db.get_db()) as conn:
        return list(conn.iterdump())


# ------------------------------------------------------------------ #
# Reading the page                                                    #
# ------------------------------------------------------------------ #

def get_page(client, url="/profile", **params):
    if params:
        url = f"{url}?{urlencode(params)}"
    response = client.get(url)
    assert response.status_code == 200, f"{url} returned {response.status_code}"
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


def descriptions(page):
    return [row[1] for row in rows(page)]


def breakdown(page):
    """Return (name, amount, percentage) for each category on the page."""
    return re.findall(
        r'<span class="profile-category-name">(.*?)</span>\s*'
        r'<span class="profile-category-amount">(.*?)</span>\s*'
        r'<span class="profile-category-pct">(.*?)</span>',
        page,
    )


def preset_links(page):
    """Return {label: (href, other attributes)} for the four preset links."""
    links = {}
    for attributes, label in re.findall(r"<a\b([^>]*)>(.*?)</a>", page, re.DOTALL):
        label = " ".join(re.sub(r"<[^>]+>", " ", label).split())
        if label in PRESETS:
            assert label not in links, f"{label!r} appears twice"
            href = re.search(r'href="([^"]*)"', attributes)
            assert href, f"{label!r} has no href"
            others = attributes.replace(href[0], "")
            links[label] = (unescape(href[1]), " ".join(others.split()))
    assert sorted(links) == sorted(PRESETS), f"Preset links found: {list(links)}"
    return links


def preset_params(page, label):
    url = urlsplit(preset_links(page)[label][0])
    assert url.path == "/profile"
    return {name: values[0] for name, values in parse_qs(url.query).items()}


def filter_form(page):
    """Return the markup of the custom range form."""
    forms = [
        form
        for form in re.findall(r"<form\b.*?</form>", page, re.DOTALL)
        if 'name="date_from"' in form
    ]
    assert len(forms) == 1, "Expected one custom range form"
    return forms[0]


def input_value(page, name):
    tag = re.search(rf'<input\b[^>]*\bname="{name}"[^>]*>', filter_form(page))
    assert tag, f"No input named {name}"
    value = re.search(r'\bvalue="([^"]*)"', tag[0])
    return value[1] if value else ""


def assert_february(page):
    assert stats(page) == ["₹1,000.00", "3", "Food"]
    assert descriptions(page) == ["on end", "middle", "on start"]
    assert breakdown(page) == [
        ("Food", "₹700.00", "70%"),
        ("Transport", "₹300.00", "30%"),
    ]


def assert_unfiltered(page):
    assert stats(page) == ["₹2,100.00", "5", "Shopping"]
    assert descriptions(page) == [
        "day after", "on end", "middle", "on start", "day before",
    ]
    assert breakdown(page) == [
        ("Shopping", "₹1,000.00", "48%"),
        ("Food", "₹700.00", "33%"),
        ("Transport", "₹300.00", "14%"),
        ("Bills", "₹100.00", "5%"),
    ]
    assert PERIOD_EMPTY not in page


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("query", [
    "",
    "?date_from=2020-02-01&date_to=2020-02-29",
    "?date_from=2020-03-01&date_to=2020-02-01",
    "?date_from=not-a-date&date_to=2020-02-29",
])
def test_signed_out_visitor_is_redirected_to_login(query):
    response = app.test_client().get(f"/profile{query}")
    assert response.status_code == 302
    assert response.location == "/login"


# ------------------------------------------------------------------ #
# Custom range                                                        #
# ------------------------------------------------------------------ #

def test_no_params_shows_all_expenses(client):
    page = get_page(client)
    assert_unfiltered(page)
    assert DATE_ERROR not in page


def test_custom_range_filters_all_sections_inclusively(client):
    page = get_page(client, **FEBRUARY)
    assert_february(page)
    assert DATE_ERROR not in page


def test_single_day_range_is_valid(client):
    page = get_page(client, date_from="2020-02-15", date_to="2020-02-15")
    assert stats(page) == ["₹300.00", "1", "Transport"]
    assert descriptions(page) == ["middle"]
    assert breakdown(page) == [("Transport", "₹300.00", "100%")]
    assert DATE_ERROR not in page


def test_percentages_are_recalculated_for_the_range(client):
    add_expenses(MAIN, [
        (10, category, "2019-06-01", None) for category in ("A", "B", "C")
    ])
    page = get_page(client, date_from="2019-06-01", date_to="2019-06-01")
    assert [pct for _, _, pct in breakdown(page)] == ["34%", "33%", "33%"]


def test_filtered_list_keeps_limit_and_newest_first_order(client):
    # Newer expenses outside the range must not use up the ten places.
    add_expenses(MAIN, [
        (1, "Food", f"2019-01-{day:02}", f"jan {day}") for day in range(1, 13)
    ])
    page = get_page(client, date_from="2019-01-01", date_to="2019-01-31")
    assert descriptions(page) == [f"jan {day}" for day in range(12, 2, -1)]
    assert stats(page)[:2] == ["₹12.00", "12"]
    assert breakdown(page) == [("Food", "₹12.00", "100%")]


def test_filtered_amounts_show_rupee_symbol(client):
    page = get_page(client, **FEBRUARY)
    amounts = [stats(page)[0]]
    amounts += [row[3] for row in rows(page)]
    amounts += [amount for _, amount, _ in breakdown(page)]
    assert len(amounts) == 6
    assert all(amount.startswith("₹") for amount in amounts), amounts


@pytest.mark.parametrize("email", [MAIN, EMPTY])
def test_range_without_expenses_shows_zero_state(email):
    page = get_page(signed_in(email), date_from="2018-01-01", date_to="2018-12-31")
    assert stats(page) == ["₹0.00", "0", "—"]
    assert rows(page) == []
    assert breakdown(page) == []
    assert page.count(PERIOD_EMPTY) == 2
    assert "No expenses yet." not in page
    assert "No spending to break down yet." not in page


def test_empty_messages_are_unchanged_without_a_filter():
    page = get_page(signed_in(EMPTY))
    assert "No expenses yet." in page
    assert "No spending to break down yet." in page
    assert PERIOD_EMPTY not in page


# ------------------------------------------------------------------ #
# Invalid input                                                       #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("params", [
    {"date_from": "2020-02-01"},
    {"date_to": "2020-02-29"},
    {"date_from": "", "date_to": ""},
    {"date_from": "not-a-date"},
    {"date_from": "not-a-date", "date_to": "also-bad"},
    {"date_from": "not-a-date", "date_to": "2020-02-29"},
    {"date_from": "2020-02-01", "date_to": "2020-02-30"},
    {"date_from": "2020-13-01", "date_to": "2020-02-29"},
    {"date_from": "01/02/2020", "date_to": "29/02/2020"},
    {"date_from": "2020-02-01T00:00:00", "date_to": "2020-02-29"},
    {"date_from": "2020-02-01", "date_to": "2020-02-29' OR '1'='1"},
    {"date_from": "'; DROP TABLE expenses; --", "date_to": "2020-02-29"},
    {"date_from": "9" * 2000, "date_to": "2020-02-29"},
], ids=[
    "only-from", "only-to", "both-empty", "lone-bad-from", "both-bad",
    "bad-from", "impossible-day", "impossible-month", "wrong-format",
    "datetime", "sql-or", "sql-drop", "very-long",
])
def test_missing_or_malformed_dates_fall_back_to_all_time(client, params):
    before = dump_db()
    page = get_page(client, **params)
    assert_unfiltered(page)
    assert DATE_ERROR not in page, "The fallback should be silent"
    assert input_value(page, "date_from") == ""
    assert input_value(page, "date_to") == ""
    assert dump_db() == before


def test_unpadded_dates_never_give_wrong_results(client):
    # strptime accepts "2020-2-1", but it sorts wrongly if compared as text.
    # Filtering correctly and treating it as malformed are both acceptable.
    page = get_page(client, date_from="2020-2-1", date_to="2020-2-29")
    if stats(page)[1] == "5":
        assert_unfiltered(page)
    else:
        assert_february(page)


def test_start_after_end_shows_error_and_all_expenses(client):
    page = get_page(client, date_from="2020-02-29", date_to="2020-02-01")
    assert page.count(DATE_ERROR) == 1
    assert_unfiltered(page)
    assert input_value(page, "date_from") == ""
    assert input_value(page, "date_to") == ""
    assert DATE_ERROR not in get_page(client), "The message should show only once"


def test_filtering_does_not_change_the_database(client):
    before = dump_db()
    get_page(client)
    get_page(client, **FEBRUARY)
    get_page(client, date_from="2020-03-01", date_to="2020-02-01")
    assert dump_db() == before


# ------------------------------------------------------------------ #
# Filter bar                                                          #
# ------------------------------------------------------------------ #

def test_filter_bar_is_above_the_summary_stats(client):
    page = get_page(client)
    first_stat = page.index("profile-stat-value")
    for text in [*PRESETS, 'name="date_from"', 'name="date_to"']:
        assert 0 <= page.find(text) < first_stat, f"{text} should be above the stats"


def test_custom_range_form_submits_both_dates_to_profile(client):
    form = filter_form(get_page(client))
    opening_tag = re.match(r"<form\b[^>]*>", form)[0]
    method = re.search(r'\bmethod="([^"]*)"', opening_tag, re.IGNORECASE)
    action = re.search(r'\baction="([^"]*)"', opening_tag)
    assert method is None or method[1].lower() == "get"
    assert action is None or action[1] in ("", "/profile")
    for name in ("date_from", "date_to"):
        tags = [t for t in re.findall(r"<input\b[^>]*>", form) if f'name="{name}"' in t]
        assert len(tags) == 1 and 'type="date"' in tags[0], f"{name}: {tags}"
    assert re.search(
        r'<button\b[^>]*>\s*Apply\s*</button>|<input\b[^>]*value="Apply"', form
    ), "Expected an Apply button"
    assert 'type="button"' not in form


def test_custom_range_inputs_show_the_applied_dates(client):
    page = get_page(client, **FEBRUARY)
    assert input_value(page, "date_from") == FEBRUARY["date_from"]
    assert input_value(page, "date_to") == FEBRUARY["date_to"]


def test_custom_range_is_visually_indicated(client):
    def without_values(form):
        return " ".join(re.sub(r'\bvalue="[^"]*"', "", form).split())

    plain = filter_form(get_page(client))
    custom = filter_form(get_page(client, **FEBRUARY))
    assert without_values(custom) != without_values(plain), (
        "The custom range needs an active state besides the filled-in dates"
    )


def test_all_time_link_has_no_params(client):
    assert preset_links(get_page(client))["All Time"][0] == "/profile"


@pytest.mark.parametrize("today, label, start, end", PRESET_WINDOWS)
def test_preset_links_carry_the_right_dates(client, monkeypatch, today, label, start, end):
    set_today(monkeypatch, today)
    assert preset_params(get_page(client), label) == {"date_from": start, "date_to": end}


@pytest.mark.parametrize("label", PRESETS)
def test_active_preset_is_highlighted(client, label):
    # A custom range matches no preset, so it shows each link's inactive markup.
    inactive = preset_links(get_page(client, **FEBRUARY))
    href = preset_links(get_page(client))[label][0]
    active = preset_links(get_page(client, href))
    highlighted = [name for name in PRESETS if active[name][1] != inactive[name][1]]
    assert highlighted == [label]


def test_filter_bar_has_no_inline_styles(client):
    assert "style=" not in get_page(client, **FEBRUARY)


@pytest.mark.parametrize("params", [
    {"date_from": "not-a-date", "date_to": "2020-02-29"},
    {"date_from": "2020-02-01"},
    {"date_from": "2020-02-29", "date_to": "2020-02-01"},
], ids=["malformed", "only-from", "reversed"])
def test_fallback_views_are_highlighted_as_all_time(client, params):
    plain = get_page(client)
    page = get_page(client, **params)
    assert preset_links(page) == preset_links(plain)
    assert filter_form(page) == filter_form(plain)


@pytest.mark.parametrize("params", [
    FEBRUARY,
    {"date_from": "2018-01-01", "date_to": "2018-12-31"},
], ids=["with-expenses", "empty-range"])
def test_filter_leaves_the_rest_of_the_page_in_place(client, params):
    page = get_page(client, **params)
    for text in [
        "Test User", MAIN, "Member since", "Total spent", "Number of expenses",
        "Top category", "Recent expenses", "Spending by category",
    ]:
        assert text in page, f"{text!r} is missing from the filtered page"


def test_preset_links_are_built_with_url_for(client):
    # url_for() includes the prefix the app is mounted under; a typed URL doesn't.
    response = client.get("/profile", base_url="http://localhost/spendly/")
    assert response.status_code == 200
    for label, (href, _) in preset_links(response.text).items():
        assert urlsplit(href).path == "/spendly/profile", f"{label}: {href}"


# ------------------------------------------------------------------ #
# Styles                                                              #
# ------------------------------------------------------------------ #

def css_rules():
    """Return (selector, declarations) for each rule in the stylesheet."""
    with open(f"{app.static_folder}/css/style.css", encoding="utf-8") as file:
        css = re.sub(r"/\*.*?\*/", "", file.read(), flags=re.DOTALL)
    return re.findall(r"([^{}]+)\{([^{}]*)\}", css)


def class_names(markup):
    return {
        name
        for value in re.findall(r'\bclass="([^"]*)"', markup)
        for name in value.split()
    }


def style_hooks(markup):
    """Return the CSS selector fragments that the tags in the markup can match."""
    hooks = {f".{name}" for name in class_names(markup)}
    # The second branch matches a bare attribute string, as preset_links() returns.
    for tag in re.findall(r"<[a-zA-Z][^>]*>|^[^<]+$", markup):
        names = re.sub(r'"[^"]*"', '""', tag)
        hooks |= {f"[{name}" for name in re.findall(r"\b((?:aria|data)-[\w-]+)", names)}
    return hooks


def is_styled(hook):
    pattern = re.escape(hook) + r"(?![\w-])"
    return any(re.search(pattern, selector) for selector, _ in css_rules())


def test_active_preset_state_is_styled(client):
    inactive = preset_links(get_page(client, **FEBRUARY))["All Time"][1]
    active = preset_links(get_page(client))["All Time"][1]
    added = style_hooks(active) - style_hooks(inactive)
    assert any(map(is_styled, added)), f"No CSS rule for the active state: {added}"


def test_active_custom_range_state_is_styled(client):
    plain = filter_form(get_page(client))
    custom = filter_form(get_page(client, **FEBRUARY))
    added = style_hooks(custom) - style_hooks(plain)
    assert any(map(is_styled, added)), f"No CSS rule for the active state: {added}"


def test_filter_bar_styles_use_css_variables_only(client):
    page = get_page(client, **FEBRUARY)
    reversed_page = get_page(client, date_from="2020-02-29", date_to="2020-02-01")
    error = re.search(rf"<\w+\b[^>]*>\s*{re.escape(DATE_ERROR)}", reversed_page)
    assert error, "Expected the error message inside an element"
    classes = class_names(filter_form(page)) | class_names(error[0])
    for _, attributes in preset_links(page).values():
        classes |= class_names(attributes)

    used = [
        (selector.strip(), declarations)
        for selector, declarations in css_rules()
        if any(re.search(rf"\.{re.escape(c)}(?![\w-])", selector) for c in classes)
    ]
    assert used, "The filter bar has no styles"
    for selector, declarations in used:
        hardcoded = re.search(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|hsl)a?\(", declarations)
        assert not hardcoded, f"{selector} hardcodes a color: {hardcoded[0]}"


# ------------------------------------------------------------------ #
# Following the presets                                               #
# ------------------------------------------------------------------ #

@pytest.mark.parametrize("today, label, start, end", PRESET_WINDOWS)
def test_preset_filters_all_sections(monkeypatch, today, label, start, end):
    set_today(monkeypatch, today)
    day_before = date.fromisoformat(start) - timedelta(days=1)
    day_after = date.fromisoformat(end) + timedelta(days=1)
    add_expenses(EMPTY, [
        (10, "In A", start, "in a"),
        (20, "In B", end, "in b"),
        (40, "Out C", day_before.isoformat(), "out c"),
        (80, "Out D", day_after.isoformat(), "out d"),
    ])
    client = signed_in(EMPTY)

    page = get_page(client, preset_links(get_page(client))[label][0])

    assert stats(page)[:2] == ["₹30.00", "2"]
    assert stats(page)[2] == "In B"
    assert sorted(descriptions(page)) == ["in a", "in b"]
    assert [(name, amount) for name, amount, _ in breakdown(page)] == [
        ("In B", "₹20.00"),
        ("In A", "₹10.00"),
    ]


def test_all_time_link_removes_the_filter(client):
    filtered = get_page(client, **FEBRUARY)
    href = preset_links(filtered)["All Time"][0]
    assert href == "/profile"
    assert_unfiltered(get_page(client, href))


# ------------------------------------------------------------------ #
# Query helpers                                                       #
# ------------------------------------------------------------------ #

def test_query_helpers_filter_by_inclusive_range():
    uid = user_id()
    assert queries.get_summary_stats(uid, **FEBRUARY) == {
        "total_spent": 1000, "transaction_count": 3, "top_category": "Food",
    }
    transactions = queries.get_recent_transactions(uid, **FEBRUARY)
    assert [t["description"] for t in transactions] == ["on end", "middle", "on start"]
    assert queries.get_category_breakdown(uid, **FEBRUARY) == [
        {"name": "Food", "amount": 700, "pct": 70},
        {"name": "Transport", "amount": 300, "pct": 30},
    ]


@pytest.mark.parametrize("bounds", [
    {},
    {"date_from": None, "date_to": None},
    {"date_from": "2020-02-01"},
    {"date_to": "2020-02-29"},
], ids=["omitted", "none", "only-from", "only-to"])
def test_query_helpers_are_unfiltered_without_both_dates(bounds):
    uid = user_id()
    assert queries.get_summary_stats(uid, **bounds) == {
        "total_spent": 2100, "transaction_count": 5, "top_category": "Shopping",
    }
    assert len(queries.get_recent_transactions(uid, **bounds)) == 5
    assert [c["name"] for c in queries.get_category_breakdown(uid, **bounds)] == [
        "Shopping", "Food", "Transport", "Bills",
    ]


def test_query_helpers_return_empty_results_for_an_empty_range():
    uid = user_id()
    empty = {"date_from": "2018-01-01", "date_to": "2018-12-31"}
    assert queries.get_summary_stats(uid, **empty) == {
        "total_spent": 0, "transaction_count": 0, "top_category": "—",
    }
    assert queries.get_recent_transactions(uid, **empty) == []
    assert queries.get_category_breakdown(uid, **empty) == []


def test_query_helpers_accept_dates_positionally():
    uid = user_id()
    start, end = FEBRUARY["date_from"], FEBRUARY["date_to"]
    assert queries.get_summary_stats(uid, start, end)["total_spent"] == 1000
    assert len(queries.get_recent_transactions(uid, 2, start, end)) == 2
    assert len(queries.get_category_breakdown(uid, start, end)) == 2


def test_recent_transactions_limit_applies_within_the_range():
    transactions = queries.get_recent_transactions(user_id(), limit=2, **FEBRUARY)
    assert [t["description"] for t in transactions] == ["on end", "middle"]


def test_query_helpers_bind_dates_as_parameters():
    # Pasted into the SQL, this would match every row. Bound as a value, it is
    # only an upper bound that sorts just after "2020-02-29".
    uid = user_id()
    hostile = {"date_from": "2020-02-01", "date_to": "2020-02-29' OR '1'='1"}
    assert queries.get_summary_stats(uid, **hostile)["transaction_count"] == 3
    assert len(queries.get_recent_transactions(uid, **hostile)) == 3
    assert sum(c["amount"] for c in queries.get_category_breakdown(uid, **hostile)) == 1000
