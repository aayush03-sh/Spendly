# Spec: Registration

## Overview

Registration lets a visitor create a Spendly account with their name, email and password. The `/register` page already renders a form, but the route only accepts GET, so submitting it returns 405. This step makes the form work: it validates the input, hashes the password, stores the user in the `users` table from Step 1, and shown a success message and then sends the visitor to the login page. It is the first route to use the database, and it comes before login (Step 3) because login needs real accounts to check against. Registration does not sign the user in; sessions belong to Step 3.

## Depends on

- Step 1, Database setup: `get_db()`, `init_db()` and the `users` table.

## Routes

- `GET /register` - show the registration form (already exists) - public
- `POST /register` - validate the form and create the account - public

Both are handled by the existing `register()` view.

`POST /register` behaviour:

| Case | Response |
|---|---|
| Valid input | Insert the user, then redirect (302) to `/login?registered=1` |
| Any field missing or blank | Re-render the form, status 400, "Please fill in all fields." |
| Email is not in a plausible `name@domain.tld` form | Re-render the form, status 400, "Please enter a valid email address." |
| Password shorter than 8 characters | Re-render the form, status 400, "Password must be at least 8 characters." |
| Email already registered, in any letter case | Re-render the form, status 409, "An account with this email already exists." |

Checks run in the order shown, and only the first error is displayed.

`GET /login` shows a success notice when `registered=1` is in the query string. Submitting the login form still returns 405 until Step 3.

## Database changes

No database changes. The `users` table already has `name`, `email` (`UNIQUE COLLATE NOCASE`), `password_hash` and `created_at`.

One new function is needed in `database/db.py`:

- `create_user(name, email, password)` - hashes the password, inserts the user, commits, and returns the new user's id. It lets `sqlite3.IntegrityError` propagate when the email is taken.

## Templates

- Create: none
- Modify:
  - `templates/register.html` - refill `name` and `email` after an error (never the password), add `minlength="8"` to the password field, and use `url_for('register')` for the form action
  - `templates/login.html` - show "Account created. Please sign in." when `registered=1` is present

## Files to change

- `app.py` - accept POST in `register()`, with validation and the redirect
- `database/db.py` - add `create_user()`
- `templates/register.html`
- `templates/login.html`
- `static/css/style.css` - add an `.auth-success` rule beside `.auth-error`
- `CLAUDE.md` - update "Current state" now that registration works and a route uses the database

## Files to create

- `tests/test_registration.py` - tests for the cases in the Routes table

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (`generate_password_hash`)
- Use CSS variables; never hardcode hex values
- All templates extend `base.html`
- Keep SQL in `database/db.py`; the route calls `create_user()`
- Close every connection, following the `closing(get_db())` pattern in `seed_db()`
- Detect duplicate emails by catching `sqlite3.IntegrityError`, not with a SELECT beforehand, which would leave a race between the check and the insert
- Strip surrounding whitespace from name and email, but never alter the password
- Validate on the server even though the form has HTML validation
- Never log the password or send it back to the page
- Leave Jinja autoescaping on for refilled values and errors
- Do not add sessions, a secret key, automatic login or `POST /login`; those belong to Step 3
- Tests must point `db.DB_PATH` at a temporary file, as `tests/test_db.py` does

## Definition of done

Run `python app.py` and open http://localhost:5001/register. To reach the server-side checks that the browser blocks, add `novalidate` to the form in dev tools or send the request with curl.

- [ ] Submitting a valid name, email and password redirects to `/login`, which shows "Account created. Please sign in."
- [ ] Opening `/login` directly shows no success notice
- [ ] The new row in `users` has the right name and email, and a `password_hash` that is not the plain password
- [ ] Registering the same email again shows the "already exists" error and adds no row
- [ ] Registering `DEMO@spendly.com` is rejected as a duplicate of the demo user
- [ ] A blank or whitespace-only name shows "Please fill in all fields."
- [ ] A malformed email such as `abc` shows the invalid email error
- [ ] A 7-character password is rejected and an 8-character one is accepted
- [ ] After an error, name and email are still filled in and the password is empty
- [ ] A name of `<b>Test</b>` with a short password reappears as literal text in the name field
- [ ] The landing, login, terms and privacy pages still load
- [ ] `pytest` passes, including the new registration tests
