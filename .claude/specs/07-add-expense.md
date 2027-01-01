# Spec: Add Expense

## Overview

Add Expense lets a signed-in user record an expense with an amount, category, date and optional description. It replaces the `/expenses/add` placeholder string with a form, and it is the first route to write to the `expenses` table: until now, the only expenses in the app are the demo user's samples. The profile page already reads, filters and summarises expenses (Steps 4 to 6), so a new expense appears there without changing any query. It comes before editing (Step 8) and deleting (Step 9), which need expenses that users have created themselves.

## Depends on

- Step 1, Database setup: `get_db()` and the `expenses` table.
- Step 3, Login and Logout: the session and `g.user`, which decide who owns the expense.
- Steps 4 and 5, Profile page: where the user lands after adding an expense, and where it is displayed.
- Step 6, Date filter: `parse_date()` in `app.py`, reused here, and the flashed messages in `profile.html`.

## Routes

- `GET /expenses/add` - show the add expense form; replaces the placeholder - logged-in
- `POST /expenses/add` - validate the form and save the expense - logged-in

Both are handled by the existing `add_expense()` view.

Form fields: `amount`, `category`, `date`, `description`.

| Case | Response |
|---|---|
| Signed out, GET or POST | Redirect (302) to `/login`; nothing is saved |
| `GET`, signed in | Render the form, status 200, with today's date filled in |
| Valid `POST` | Save the expense, flash "Expense added.", then redirect (302) to `/profile` |
| Amount, category or date missing or blank | Re-render the form, status 400, "Please fill in the amount, category and date." |
| Amount is not a plain number with at most 2 decimal places, or is not above 0 | Re-render the form, status 400, "Amount must be a number above 0 with up to 2 decimal places." |
| Amount is above 10,000,000 | Re-render the form, status 400, "Amount can't be more than ₹10,000,000." |
| Category is not in the list | Re-render the form, status 400, "Please choose a category from the list." |
| Date is not a real `YYYY-MM-DD` date | Re-render the form, status 400, "Please enter a valid date." |
| Description is longer than 200 characters | Re-render the form, status 400, "Description can't be longer than 200 characters." |

Checks run in the order shown, and only the first error is displayed. Every error keeps what the user entered in all four fields. The one exception is a category that isn't in the list, which only a tampered form can send: the list goes back to "Choose a category". The server sends the other values back unchanged, but a browser shows an empty field for a value its input type can't display, such as `abc` as a number or `2026-02-30` as a date. Only someone who bypasses the browser's checks can see that.

Other behaviour:

- Leading and trailing whitespace is removed from every field before it is checked.
- A blank description is stored as `NULL`, which the profile page shows as "—".
- Past and future dates are both accepted. The "This Month" filter already runs to the end of the month, so upcoming bills have a place there.
- Submitting a valid form disables the "Add expense" button, so a double-click doesn't save the expense twice. The button works again if the user returns with the browser's Back button. This runs in the browser only: the server doesn't detect duplicates, because two identical expenses can both be real, and the form still works without JavaScript.
- The expense always belongs to the signed-in user. A `user_id` sent with the form is ignored.

## Database changes

No database changes. The `expenses` table already has `user_id`, `amount` (`REAL`, `CHECK (amount > 0)`), `category`, `date`, `description` (nullable) and `created_at`.

Two additions are needed in `database/db.py`:

- `CATEGORIES` - the allowed categories, in display order: Food, Transport, Bills, Health, Entertainment, Shopping, Other. These are the ones `SAMPLE_EXPENSES` already uses. They are checked in Python, not by a database constraint, because changing an existing SQLite table's constraints means rebuilding it.
- `create_expense(user_id, amount, category, date, description=None)` - inserts the expense, commits, and returns its id.

## Templates

- Create:
  - `templates/add_expense.html` - the form, with a labelled input for each field, a submit button and a "Cancel" link to `/profile`
- Modify:
  - `templates/profile.html` - add an "Add expense" link to `url_for('add_expense')`, visible whether or not the user has expenses, and show the "Expense added." message in a success style at the top of the page. The date filter's error must keep its current place and style

## Files to change

- `app.py` - replace the `add_expense()` placeholder, add the validation, and move the route out of the placeholder section
- `database/db.py` - add `CATEGORIES` and `create_expense()`
- `templates/profile.html`
- `static/css/style.css` - styles for the form page, the "Add expense" link and the success message, including at mobile width
- `CLAUDE.md` - update "Current state": Step 7 is done, and a route now writes to the `expenses` table

## Files to create

- `templates/add_expense.html`
- `static/js/add_expense.js` - disables the submit button after the first submit; loaded through the `scripts` block
- `tests/test_07-add-expense.py` - written from this spec by `spendly-test-writer`

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (this step doesn't touch passwords)
- Use CSS variables; never hardcode hex values
- All templates extend `base.html`
- No inline styles
- Keep the insert in `database/db.py`, because `database/queries.py` is read-only. Close the connection with the `closing(get_db())` pattern
- Take the owner from `g.user["id"]`, never from the form or the URL
- Validate on the server even though the browser checks the form too. Use `required`, `min`, `max`, `step="0.01"`, `maxlength` and `type="date"` as conveniences only
- Accept only plain ASCII digits with an optional decimal part for the amount. The digits before the point can be left out, because browsers submit `.5` as typed. `float()` and `Decimal()` alone also accept `nan`, `inf`, `1e5` and `1_000`, which must all be rejected
- Reuse `parse_date()` and store the value it returns, so that dates stay zero-padded and sort correctly as text
- Pass `CATEGORIES` to the template; don't repeat the list in the HTML
- Redirect after a successful save, so that reloading the page doesn't add the expense twice
- Give the success message its own flash category, so `profile.html` can tell it from the date filter's error
- Reuse the existing form and button classes where they fit
- Follow the signed-out check in `profile()`. Do not add a `login_required` helper
- Leave the edit and delete placeholders (Steps 8 and 9) as they are
- Tests must point `db.DB_PATH` at a temporary file

## Definition of done

Run `python app.py`, open http://localhost:5001/login and sign in as `demo@spendly.com` / `demo123`. To reach the server-side checks that the browser blocks, add `novalidate` to the form in dev tools.

- [ ] The profile page has an "Add expense" link that opens the form
- [ ] The form shows today's date and a list of the 7 categories
- [ ] Adding ₹250.50 for Food with today's date returns to `/profile`, which shows "Expense added." and lists the expense
- [ ] The total spent rises by ₹250.50, the number of expenses by 1, and the Food total by ₹250.50
- [ ] Reloading the profile page doesn't add the expense again, and the success message is gone
- [ ] With the network slowed down in dev tools, double-clicking "Add expense" saves one expense
- [ ] Going back to the form with the browser's Back button leaves "Add expense" usable
- [ ] An expense without a description shows "—" in the table
- [ ] A blank amount, category or date shows "Please fill in the amount, category and date."
- [ ] Amounts of `0`, `-5`, `abc`, `1.234`, `nan`, `inf`, `1e5` and `1_000` each show the amount error, and nothing is saved
- [ ] An amount of `10000000` is accepted, and `10000000.01` is rejected
- [ ] A category changed to `Travel` in dev tools is rejected
- [ ] A date of `2026-02-30` is rejected
- [ ] A description of 200 characters is accepted, and one of 201 is rejected
- [ ] After any error, all four fields still hold what was entered, except a category that isn't in the list and values the browser can't display (check those in the page source)
- [ ] A description of `<b>Test</b>` appears as literal text on the profile page
- [ ] Opening `/expenses/add` while signed out redirects to `/login`
- [ ] An expense added by one user doesn't appear on another user's profile
- [ ] An expense dated outside the active date filter is hidden by it, and one inside is shown
- [ ] Reversed filter dates still show "Start date must be before end date." in its current place and style
- [ ] The form is usable at mobile width
- [ ] `pytest` passes, including the new add expense tests
