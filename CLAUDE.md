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
- **Login (Step 3, not done):** `/login` renders its form, but the route only accepts GET, so submitting it returns 405.
- **Stubbed in `app.py`:** `/logout` (Step 3), `/profile` (Step 4), `/expenses/add` (Step 7), `/expenses/<id>/edit` (Step 8) and `/expenses/<id>/delete` (Step 9) return placeholder strings.
- **Database (Step 1, done):** `database/db.py` provides `get_db()` (the caller must close the connection), `init_db()`, `seed_db()` and `create_user()` for the `users` and `expenses` tables. `python app.py` runs `init_db()` and `seed_db()` at startup; importing `app` or using `flask run` does not, so registering fails until `python app.py` has created the tables once. Seeding is skipped once any user exists. The demo login is `demo@spendly.com` / `demo123`. The file is `expense_tracker.db` in the repo root (gitignored); only `/register` uses it so far.

## Architecture

- All routes live in `app.py` on a module-level `app`; there is no app factory and there are no blueprints.
- Every page extends `templates/base.html`, which provides the navbar, footer and the blocks `title`, `head`, `content` and `scripts`. The navbar always shows the signed-out links; there is no session handling yet.
- `login.html` and `register.html` already display an `error` variable when the route passes one. Field names are `email` and `password`, plus `name` on register.
- `static/js/main.js` loads on every page. Page-specific scripts go in their own file, loaded through the `scripts` block (see `landing.js`).
- All styles are in the single file `static/css/style.css`, split by section comments, with design tokens as CSS variables in `:root`. Landing page styles were deliberately merged into it, so don't add a separate per-page stylesheet.
- The landing hero uses the `landing-*` classes, with its own colors scoped on `.landing-hero`. The older `.hero*` and `.mock-*` rules in `style.css` are left over from the previous design and no template uses them.
