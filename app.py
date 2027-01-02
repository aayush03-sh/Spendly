import os
import re
import secrets
import sqlite3
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database import queries
from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)
from database.queries import get_expense_by_id, update_expense

app = Flask(__name__)
# The key signs the session cookie, so it must never be committed. The random
# fallback signs everyone out whenever the server restarts.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex()
# Stops other sites from submitting the logout form with the user's cookie.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Only catches obvious mistakes; it doesn't prove the address exists.
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")
MIN_PASSWORD_LENGTH = 8

# Decimal() alone would also accept "nan", "1e5" and "1_000".
AMOUNT_PATTERN = re.compile(r"[0-9]*(\.[0-9]{1,2})?")
MAX_AMOUNT = 10_000_000
MAX_DESCRIPTION_LENGTH = 200


def registration_error(name, email, password):
    """Return a message for the first problem found, or None if all is well."""
    if not name or not email or not password.strip():
        return "Please fill in all fields."
    if not EMAIL_PATTERN.fullmatch(email):
        return "Please enter a valid email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    return None


def parse_date(value):
    """Return a date as "YYYY-MM-DD", or None if it is missing or malformed."""
    try:
        # strptime also accepts "2026-1-5"; isoformat() adds the zeros that
        # comparing dates as text relies on.
        return datetime.strptime(value.strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def expense_error(amount, category, date, description):
    """Return a message for the first problem found, or None if all is well."""
    if not amount or not category or not date:
        return "Please fill in the amount, category and date."
    if not AMOUNT_PATTERN.fullmatch(amount) or Decimal(amount) <= 0:
        return "Amount must be a number above 0 with up to 2 decimal places."
    if Decimal(amount) > MAX_AMOUNT:
        return f"Amount can't be more than ₹{MAX_AMOUNT:,}."
    if category not in CATEGORIES:
        return "Please choose a category from the list."
    if parse_date(date) is None:
        return "Please enter a valid date."
    if len(description) > MAX_DESCRIPTION_LENGTH:
        return f"Description can't be longer than {MAX_DESCRIPTION_LENGTH} characters."
    return None


def submitted_expense():
    """Return the expense form's fields as entered, without surrounding spaces."""
    return {
        field: request.form.get(field, "").strip()
        for field in ("amount", "category", "date", "description")
    }


def expense_form(template, expense, error=None):
    """Return the add or edit form and its status, which is 400 if there is an error."""
    page = render_template(
        template,
        error=error,
        expense=expense,
        categories=CATEGORIES,
        max_amount=MAX_AMOUNT,
        max_description_length=MAX_DESCRIPTION_LENGTH,
    )
    return page, 400 if error else 200


def requested_period(args):
    """Return the date range to filter by; both dates are None for all time."""
    date_from = parse_date(args.get("date_from", ""))
    date_to = parse_date(args.get("date_to", ""))
    if date_from and date_to:
        if date_from <= date_to:
            return {"date_from": date_from, "date_to": date_to}
        flash("Start date must be before end date.")
    return {"date_from": None, "date_to": None}


def months_before(day, months):
    """Return the same day some months earlier, or that month's last day if shorter."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    month += 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def date_presets(today, period):
    """Return each quick filter's label, inclusive dates and whether it is active."""
    month_end = today.replace(day=monthrange(today.year, today.month)[1])
    ranges = [
        ("This Month", today.replace(day=1), month_end),
        ("Last 3 Months", months_before(today, 3), today),
        ("Last 6 Months", months_before(today, 6), today),
    ]
    presets = [
        (label, {"date_from": start.isoformat(), "date_to": end.isoformat()})
        for label, start, end in ranges
    ]
    presets.append(("All Time", {"date_from": None, "date_to": None}))
    return [
        {"label": label, "dates": dates, "active": dates == period}
        for label, dates in presets
    ]


@app.before_request
def load_current_user():
    """Set g.user to the signed-in user's row, or None."""
    g.user = None
    if request.endpoint == "static" or "user_id" not in session:
        return
    g.user = get_user_by_id(session["user_id"])
    if g.user is None:
        # The account was deleted after signing in.
        session.clear()


@app.template_filter("rupees")
def format_rupees(amount):
    """Format 6099.25 as ₹6,099.25."""
    return f"₹{amount:,.2f}"


@app.template_filter("short_date")
def format_short_date(value):
    """Format "2026-12-05" as 5 Dec 2026."""
    day = date.fromisoformat(value)
    return f"{day.day} {day:%b %Y}"


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("profile"))
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    error = registration_error(name, email, password)
    status = 400
    if error is None:
        try:
            create_user(name, email, password)
            return redirect(url_for("login", registered=1))
        except sqlite3.IntegrityError:
            error = "An account with this email already exists."
            status = 409

    return render_template("register.html", error=error, name=name, email=email), status


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("profile"))
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    if not email or not password.strip():
        error = "Please fill in all fields."
        status = 400
    else:
        user = get_user_by_email(email)
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("profile"))
        # Same message either way, so it doesn't reveal which part was wrong.
        error = "Incorrect email or password."
        status = 401

    return render_template("login.html", error=error, email=email), status


# POST only, so a link or image on another site can't sign the user out.
@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    if g.user is None:
        return redirect(url_for("login"))

    period = requested_period(request.args)
    presets = date_presets(date.today(), period)
    user = queries.get_user_by_id(g.user["id"])
    transactions = queries.get_recent_transactions(g.user["id"], **period)
    summary = queries.get_summary_stats(g.user["id"], **period)
    categories = queries.get_category_breakdown(g.user["id"], **period)

    return render_template(
        "profile.html",
        user=user,
        transactions=transactions,
        summary=summary,
        categories=categories,
        presets=presets,
        custom_range=not any(preset["active"] for preset in presets),
        **period,
    )


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if g.user is None:
        return redirect(url_for("login"))

    if request.method == "GET":
        return expense_form("add_expense.html", {"date": date.today().isoformat()})

    expense = submitted_expense()
    error = expense_error(**expense)
    if error:
        return expense_form("add_expense.html", expense, error)

    create_expense(
        g.user["id"],
        float(expense["amount"]),
        expense["category"],
        parse_date(expense["date"]),
        expense["description"] or None,
    )
    flash("Expense added.", "success")
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    if g.user is None:
        return redirect(url_for("login"))

    saved = get_expense_by_id(id, g.user["id"])
    if saved is None:
        # Same response for another user's expense, so it doesn't reveal that it exists.
        abort(404)

    if request.method == "GET":
        saved["amount"] = f"{saved['amount']:.2f}"
        saved["description"] = saved["description"] or ""
        return expense_form("edit_expense.html", saved)

    expense = submitted_expense()
    error = expense_error(**expense)
    if error:
        return expense_form("edit_expense.html", {**expense, "id": id}, error)

    updated = update_expense(
        id,
        g.user["id"],
        float(expense["amount"]),
        expense["category"],
        parse_date(expense["date"]),
        expense["description"] or None,
    )
    if not updated:
        # It was deleted after the check above.
        abort(404)
    flash("Expense updated.", "success")
    return redirect(url_for("profile"))


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    init_db()
    seed_db()
    app.run(debug=True, port=5001)
