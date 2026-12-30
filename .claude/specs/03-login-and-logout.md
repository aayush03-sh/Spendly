# Spec: Login and Logout

## Overview

Login lets a registered user sign in with their email and password, and logout ends that session. The `/login` page already renders a form, but the route only accepts GET, so submitting it returns 405, and `/logout` is a placeholder string. This step checks credentials against the `users` table, remembers the user in Flask's signed session cookie, and makes the navbar reflect whether someone is signed in. It follows registration (Step 2), which creates the accounts, and comes before the profile and expense pages (Step 4 onwards), which need to know whose data to show.

## Depends on

- Step 1, Database setup: `get_db()` and the `users` table.
- Step 2, Registration: `create_user()`, hashed passwords and the `/login?registered=1` notice.

## Routes

- `GET /login` - show the login form (already exists) - public
- `POST /login` - check the credentials and start a session - public
- `POST /logout` - end the session; replaces the GET placeholder - public (harmless when signed out)

`POST /login` behaviour:

| Case | Response |
|---|---|
| Correct email (any letter case) and password | Start a session, then redirect (302) to `/` |
| Email or password missing or blank | Re-render the form, status 400, "Please fill in all fields." |
| Unknown email, or wrong password | Re-render the form, status 401, "Incorrect email or password." |

Other behaviour:

- `POST /logout` clears the session and redirects (302) to `/`, whether or not anyone was signed in. `GET /logout` returns 405, so a link or image on another site can't sign a user out.
- A signed-in user who opens `/login` or `/register` is redirected to `/`, for both GET and POST.
- Login redirects to the landing page because `/profile` is still a placeholder without a navbar. Step 4 can change the destination.

## Database changes

No database changes. The `users` table already has everything needed, and its `email` column is `COLLATE NOCASE`, so lookups ignore letter case.

Two new functions are needed in `database/db.py`:

- `get_user_by_email(email)` - returns the user row, or `None`
- `get_user_by_id(user_id)` - returns the user row, or `None`

## Templates

- Create: none
- Modify:
  - `templates/base.html` - when signed in, replace "Sign in" and "Get started" with the user's name and a "Sign out" button inside a `POST` form to `url_for('logout')`
  - `templates/login.html` - refill `email` after an error (never the password) and use `url_for('login')` for the form action

## Files to change

- `app.py` - secret key and cookie settings, loading the current user, `POST /login`, `POST /logout`, and the signed-in redirects
- `database/db.py` - add the two lookup functions
- `templates/base.html`
- `templates/login.html`
- `static/css/style.css` - navbar styles for the user's name and the sign-out button, including at mobile width
- `CLAUDE.md` - update "Current state" and the navbar note under "Architecture", and document `SECRET_KEY`

## Files to create

- `tests/test_auth.py` - tests for the behaviour above

## New dependencies

No new dependencies. Use Flask's built-in `session`.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; verify them with `check_password_hash`
- Use CSS variables; never hardcode hex values
- All templates extend `base.html`
- Keep SQL in `database/db.py`, and close every connection with the `closing(get_db())` pattern
- Read the secret key from the `SECRET_KEY` environment variable. If it is unset, generate a random one at startup with `secrets.token_hex()`. Never commit a key: anyone who knows it can forge a session. With a random key, users are signed out whenever the server restarts, including debug reloads
- Set `SESSION_COOKIE_SAMESITE` to `"Lax"`, so other sites can't submit the logout form with the user's cookie. Keep Flask's default `HttpOnly`
- Store only `user_id` in the session, and call `session.clear()` before setting it
- Load the user into `g.user` before each request, skipping static files. Query the database only when the session has a `user_id`, so public pages still work before the tables exist
- If the session's `user_id` no longer matches a user, clear the session and treat the visitor as signed out
- Use the same message and status for an unknown email and a wrong password
- Strip whitespace from the email, but never alter the password
- Don't apply the 8-character minimum at login; the demo password `demo123` has 7
- Never log the password or send it back to the page
- Do not add a `login_required` helper, "remember me", password reset or a `next` redirect. The placeholder routes for Steps 4 and 7-9 stay as they are
- Tests must point `db.DB_PATH` at a temporary file, as `tests/test_registration.py` does

## Definition of done

Run `python app.py` and open http://localhost:5001/login. To reach the server-side checks that the browser blocks, add `novalidate` to the form in dev tools or send the request with curl.

- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to `/`, and the navbar shows "Demo User" and "Sign out"
- [ ] Signing in as `DEMO@spendly.com` also works
- [ ] A newly registered account can sign in
- [ ] A wrong password and an unknown email both show "Incorrect email or password."
- [ ] A blank email or password shows "Please fill in all fields."
- [ ] After an error, the email is still filled in and the password is empty
- [ ] The user stays signed in across the landing, terms and privacy pages
- [ ] Opening `/login` or `/register` while signed in redirects to `/`
- [ ] "Sign out" returns to `/`, and the navbar shows "Sign in" and "Get started" again
- [ ] Opening `/logout` directly in the browser returns 405 and does not sign the user out
- [ ] Deleting the signed-in user's row and reloading shows the signed-out navbar, not an error
- [ ] "Sign out" is visible and usable at mobile width
- [ ] A user named `<b>Test</b>` appears as literal text in the navbar
- [ ] With `SECRET_KEY` set, a signed-in user stays signed in after a server restart
- [ ] `/login?registered=1` still shows "Account created. Please sign in."
- [ ] `pytest` passes, including the new login and logout tests
