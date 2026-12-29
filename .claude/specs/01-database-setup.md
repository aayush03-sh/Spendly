# Spec: Step 1, Database setup

## Goal

Give Spendly a SQLite data layer that later steps (auth, profile, expense CRUD) build on. No routes change.

## Interface (`database/db.py`)

- `get_db()` returns a connection to `expense_tracker.db` in the repo root, with `sqlite3.Row` rows and foreign keys enabled. The caller closes it.
- `init_db()` creates the tables with `CREATE TABLE IF NOT EXISTS`. Safe to run repeatedly.
- `seed_db()` inserts one demo user (`demo@spendly.com` / `demo123`) and 8 expenses dated in the current month. Does nothing if any user exists.

`python app.py` runs `init_db()` then `seed_db()` before starting the server. Importing `app` does not touch the database.

## Schema

**users**: `id`, `name`, `email` (unique, case-insensitive), `password_hash`, `created_at`

**expenses**: `id`, `user_id` (references `users`, deleted with the user), `amount` (rupees, greater than 0), `category`, `date` (`YYYY-MM-DD`), `description` (optional), `created_at`

Sample categories: Food, Transport, Bills, Health, Entertainment, Shopping, Other.

## Rules

- Standard library `sqlite3` only, no ORM and no new dependencies.
- Passwords are stored hashed, using werkzeug.
- Values go into SQL through `?` placeholders.
