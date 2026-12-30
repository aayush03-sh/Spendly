# Spec: Profile Page Design

## Overview

The profile page is the first page that belongs to a signed-in user. It replaces the `/profile` placeholder string with a designed page showing the user's account details, a summary of their spending and their most recent expenses. It is also the first page to read the `expenses` table. It follows login (Step 3), which tells the app whose data to show, and comes before the add, edit and delete steps (Steps 7-9), which will change that data. The page is read-only: it has no profile editing, date filters or charts.

## Depends on

- Step 1, Database setup: `get_db()`, the `users` and `expenses` tables, and the demo user's sample expenses.
- Step 2, Registration: new accounts, which have no expenses and so show the empty state.
- Step 3, Login and Logout: the session, `g.user` and the signed-in navbar.

## Routes

- `GET /profile` - show the signed-in user's profile; replaces the placeholder - logged-in

Behaviour:

| Case | Response |
|---|---|
| Signed in | Render `profile.html`, status 200 |
| Signed out, or the account no longer exists | Redirect (302) to `/login` |

Redirect changes, now that `/profile` is a real page:

- A successful `POST /login` redirects to `/profile` instead of `/`.
- A signed-in user who opens `/login` or `/register` is redirected to `/profile` instead of `/`.
- `POST /logout` still redirects to `/`.

## Page content

1. **Account card:** an avatar circle with the first letter of the name in upper case, then the name, email and "Member since <Month YYYY>" from `created_at`.
2. **Summary:** three tiles covering all of the user's expenses.
   - Total spent
   - Number of expenses
   - Top category, meaning the one with the highest total; ties go to the alphabetically first
3. **Recent expenses:** a table of the 5 latest, with date, description, category and amount. Newest `date` first, then highest `id`. A missing description shows as "—".

With no expenses, the tiles show ₹0.00, 0 and "—", and "No expenses yet." replaces the table.

Amounts use the ₹ sign, comma thousands separators and two decimals, such as ₹6,099.25. Dates appear like "15 Dec 2026".

## Database changes

No database changes. The existing `users` and `expenses` columns cover everything on the page.

Two new functions are needed in `database/db.py`:

- `get_expense_summary(user_id)` - returns the total, count and top category; 0, 0 and `None` when there are no expenses
- `get_recent_expenses(user_id, limit=5)` - returns the latest expense rows, or an empty list

## Templates

- Create:
  - `templates/profile.html` - the page described above
- Modify:
  - `templates/base.html` - make the user's name in the navbar a link to `url_for('profile')`

## Files to change

- `app.py` - implement `profile()`, move it out of the placeholder section, and update the login and register redirects
- `database/db.py` - add the two query functions
- `templates/base.html`
- `static/css/style.css` - add a "Profile page" section, and adjust `.nav-user` for its use as a link
- `tests/test_auth.py` - update the tests that expect the old redirects
- `CLAUDE.md` - update "Current state": Step 4 is done, the redirects go to `/profile`, and a route now uses `expenses`

## Files to create

- `templates/profile.html`
- `tests/test_profile.py` - tests for access, page content, the empty state and keeping users' data separate

## New dependencies

No new dependencies.

## Rules for implementation

- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug
- Use CSS variables; never hardcode hex values
- All templates extend `base.html`
- Keep SQL in `database/db.py`, and close every connection with the `closing(get_db())` pattern
- Filter every expense query by `user_id`, taken from `g.user`. Never accept a user id from the URL or form
- Check `g.user` inside `profile()`. A shared `login_required` helper can wait until more routes need it
- Never pass `password_hash` to the page or display it
- Leave Jinja autoescaping on for names, emails, categories and descriptions
- Put all styles in `static/css/style.css`, with class names starting `profile-`. Do not add a separate stylesheet or inline styles
- Reuse the existing fonts, radius and colour variables. Do not add an icon library
- Right-align amounts and use `font-variant-numeric: tabular-nums`
- Use a real `<table>` with `<th scope="col">` headings
- On narrow screens, stack the tiles and let the table scroll inside its card, so the page itself never scrolls sideways
- Long names and emails must wrap or truncate without breaking the layout
- Do not link to the add, edit or delete routes, which are still placeholders
- Tests must point `db.DB_PATH` at a temporary file, as the existing tests do

## Definition of done

Run `python app.py` and open http://localhost:5001/login. The sample figures below assume a freshly seeded database.

- [ ] Signing in as `demo@spendly.com` / `demo123` opens `/profile`
- [ ] The page shows "Demo User", the email, the avatar letter "D" and the month the account was created
- [ ] The tiles show ₹6,099.25, 8 and "Shopping"
- [ ] The table shows 5 expenses, newest first, with ₹ amounts
- [ ] A newly registered user sees ₹0.00, 0, "—" and "No expenses yet.", and none of the demo user's expenses
- [ ] Opening `/profile` while signed out redirects to `/login`
- [ ] Deleting the signed-in user's row and reloading `/profile` redirects to `/login`, not an error
- [ ] Opening `/login` or `/register` while signed in redirects to `/profile`
- [ ] The navbar name links to `/profile`, and "Sign out" still returns to `/`
- [ ] A user named `<b>Test</b>` appears as literal text on the page
- [ ] At 375px wide, the tiles stack and the page does not scroll sideways
- [ ] The page source does not contain the password hash
- [ ] The landing, terms and privacy pages still load
- [ ] `pytest` passes, including the new profile tests
