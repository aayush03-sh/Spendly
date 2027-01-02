# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Spendly is a personal expense tracker (amounts in ₹) built with Flask, Jinja templates, vanilla JS and SQLite. It is a step-by-step teaching project: much of the backend is intentionally stubbed, with comments marking what students implement in each step.

## Commands

The virtualenv is in `venv/` (Windows layout). From PowerShell:

```powershell
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py                                # dev server with debug on http://localhost:5001
pytest                                       # all tests
pytest tests/test_db.py::test_unknown_user_rejected   # a single test
```

Database tests point `db.DB_PATH` at a temporary file, so they never touch the development database. There is no lint or build step.

## Current state

- **Working:** the landing, terms and privacy pages, and registration (Step 2). `POST /register` validates the form, creates the user and redirects to `/login?registered=1`, which shows a success notice; it does not sign the user in.
- **Login and logout (Step 3, done):** `POST /login` checks the credentials, stores `user_id` in the session and redirects to `/profile`. `/logout` accepts POST only. Signed-in users who open `/login` or `/register` are redirected to `/profile`. There is no `login_required` helper yet.
- **Profile (Steps 4 and 5, done):** `/profile` is read-only and shows the signed-in user's account details, spending summary, 10 latest expenses (each with an "Edit" link) and spending by category. Its data comes from `database/queries.py`, which returns plain dicts and has no Flask imports: `get_user_by_id()`, `get_summary_stats()`, `get_recent_transactions()` and `get_category_breakdown()`. Signed-out visitors are redirected to `/login`.
- **Date filter (Step 6, done):** `/profile` accepts `date_from` and `date_to` (`YYYY-MM-DD`, inclusive), which limit the summary, expenses and category breakdown together. If either is missing or malformed, all expenses are shown; reversed dates also flash an error, which `profile.html` displays. The presets are built by `date_presets()` in `app.py`.
- **Add expense (Step 7, done):** `/expenses/add` shows the form and saves the expense for the signed-in user, then redirects to `/profile` with a flashed message. Signed-out visitors are redirected to `/login`. `expense_error()` in `app.py` validates the form. `static/js/add_expense.js` disables the submit button after the first submit, so a double-click doesn't save the expense twice; the server doesn't detect duplicates. Flash success messages with the category `"success"`: `profile.html` shows those at the top of the page, and messages without a category as date filter errors.
- **Edit expense (Step 8, done):** `/expenses/<id>/edit` shows the saved expense in the same form and updates it, then redirects to `/profile` with a flashed message. A missing expense and another user's expense both return 404. `get_expense_by_id()` and `update_expense()` in `database/queries.py` both filter on `user_id`; `update_expense()` is the only write in that file. The add and edit forms share `templates/_expense_fields.html`, `add_expense.js`, and `submitted_expense()`, `expense_error()` and `expense_form()` in `app.py`.
- **Stubbed in `app.py`:** `/expenses/<id>/delete` (Step 9) returns a placeholder string.
- **Database (Step 1, done):** `database/db.py` provides `get_db()` (the caller must close the connection), `init_db()`, `seed_db()`, `create_user()`, `create_expense()`, `get_user_by_email()` and `get_user_by_id()` for the `users` and `expenses` tables, plus `CATEGORIES`, the allowed expense categories (checked in `app.py`, not by the database). `python app.py` runs `init_db()` and `seed_db()` at startup; importing `app` or using `flask run` does not, so registering and signing in fail until `python app.py` has created the tables once. Seeding is skipped once any user exists. The demo login is `demo@spendly.com` / `demo123`. The file is `expense_tracker.db` in the repo root (gitignored); `/profile` and `/expenses/<id>/edit` read the `expenses` table, and `/expenses/add` and `/expenses/<id>/edit` write to it.

## Architecture

- All routes live in `app.py` on a module-level `app`; there is no app factory and there are no blueprints.
- Every page extends `templates/base.html`, which provides the navbar, footer and the blocks `title`, `head`, `content` and `scripts`. `_expense_fields.html` is not a page; the two expense forms include it. The navbar shows the user's name (a link to `/profile`) and "Sign out" when `g.user` is set, and the signed-out links otherwise.
- `load_current_user()` in `app.py` runs before every request and sets `g.user` to the signed-in user's row or `None`, using `get_user_by_id()` from `database/db.py` (the one in `queries.py` returns a dict for display). It only queries the database when the session has a `user_id`.
- The `rupees` and `short_date` template filters in `app.py` format amounts and stored `YYYY-MM-DD` dates.
- The session key comes from the `SECRET_KEY` environment variable. Without it, a random key is generated at startup, so every server restart (including debug reloads) signs users out. Never commit a key.
- `login.html` and `register.html` already display an `error` variable when the route passes one. Field names are `email` and `password`, plus `name` on register.
- `static/js/main.js` loads on every page. Page-specific scripts go in their own file, loaded through the `scripts` block (see `landing.js`).
- All styles are in the single file `static/css/style.css`, split by section comments, with design tokens as CSS variables in `:root`. Landing page styles were deliberately merged into it, so don't add a separate per-page stylesheet.
- The landing hero uses the `landing-*` classes, with its own colors scoped on `.landing-hero`. The older `.hero*` and `.mock-*` rules in `style.css` are left over from the previous design and no template uses them.

## Subagents

Project subagents live in `.claude/agents/`. After implementing any feature, invoke them in this order:

1. `spendly-test-writer` writes the feature's pytest cases from its spec in `.claude/specs/`, not from the implementation. Give it the spec path, and don't describe how the code works.
2. `spendly-test-runner` runs those tests and explains any failures. It edits nothing.
3. `spendly-security-reviewer` and `spendly-quality-reviewer` review the diff once the tests pass. They can run at the same time and edit nothing.
4. `spendly-reviewer` checks the diff against the spec and this file. It reports findings and edits nothing.

`/test-feature <spec-name>` runs steps 1 and 2, and `/code-review-feature <spec-name>` runs step 3. `/ship-feature` commits, pushes and prepares the pull request; only the user starts it.

When a spec-based test fails, fix the code or clarify the spec; don't weaken the test to match the code.
