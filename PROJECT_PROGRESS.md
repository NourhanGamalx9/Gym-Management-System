# PROJECT_PROGRESS.md - Gym Management System

## Status
| Phase | Title | Status |
|---|---|---|
| 1 | Inspect files, checklist, architecture, DB plan, roadmap | Done - approved |
| 2 | Database, models, sample data | Done - approved |
| 3 | Flask structure + authentication | Done - approved |
| 4 | Layout, sidebar, navbar, dashboard | Done - approved |
| 5 | Members, Trainers, Plans | Done - approved |
| 6 | Subscriptions, Payments | Done - approved |
| 7 | Search, filtering, reports, charts | Done - approved |
| 8 | Testing, bug fixes, role verification (+ user management) | Done - approved |
| 9 | Documentation, ERD, README, start.bat, packaging | **Done - awaiting final approval** |

## Phase 2 - Completed
- SQLite schema with 6 related tables, primary/foreign keys, CHECK/UNIQUE rules, indexes (`app/schema.sql`).
- Flask-independent database module (`app/db.py`): connection with foreign keys ON, `init_db`, `database_has_data`.
- Model classes (dataclasses) for every table, plus the subscription-status rule (`app/utils/dates.py`).
- Seed script generating realistic sample data relative to today (`scripts/seed_database.py`).
- 25 automated tests (`tests/test_database.py`) - all passing.

### Files created
config.py, app/__init__.py, app/db.py, app/schema.sql,
app/models/{__init__,base,user,member,trainer,plan,subscription,payment}.py,
app/utils/{__init__,constants,dates}.py, app/routes/__init__.py, app/services/__init__.py,
scripts/{__init__,seed_database}.py, tests/{__init__,test_database}.py, instance/gym.db, PROJECT_PROGRESS.md

### Sample data (as of 2026-11-28)
3 users, 6 trainers, 6 plans (1 discontinued), 40 members, 101 subscriptions
(19 active, 7 expiring soon, 2 upcoming, 73 expired), 111 payments, 72,475 EGP revenue over 13 months.

### Test accounts
| Role | Username | Password |
|---|---|---|
| Admin | admin | Admin@123 |
| Staff | staff | Staff@123 |
| Staff | sara.staff | Staff@123 |

### Decisions and changes from the Phase 1 plan
- Column renamed `price_paid_snapshot` -> `price_at_purchase`.
- Subscription end date is inclusive: `end = start + duration_days - 1`; a renewal starts the day after the previous end.
- 6 plans (5 active + 1 discontinued "Summer Special" used only in old history).
- Member status is fully calculated (no "inactive" flag on members); a member whose subscriptions all ended simply shows as Expired.
- Passwords hashed with Werkzeug `pbkdf2:sha256` (works on every Windows Python build).
- Tests use Python's built-in `unittest` (no extra install needed).
- Rules left for the service layer (Phase 5-6): payments of a subscription must not exceed its price; empty email saved as NULL.

### Problems / incomplete
- None in Phase 2.
- Phase 2 note (resolved in Phase 3): Flask-Login was installed from the uploaded wheel; Flask-WTF dropped in favour of a custom CSRF check.
- Bootstrap, Bootstrap Icons and Chart.js were supplied by the user in Phase 4 (stored in app/static/vendor/).

### How to run
    python scripts/seed_database.py --reset
    python -m unittest discover -s tests -v

---

## Phase 3 - Completed (Flask structure + authentication)
- Application factory `create_app()` with per-request database connection, error pages (400/403/404/405/500) and security headers.
- Login/logout with Flask-Login; passwords checked against Werkzeug hashes; generic error for wrong username/password; disabled accounts blocked (also mid-session).
- Role protection: `@login_required`, `@roles_required(...)`, `@admin_required` (not logged in -> login page; wrong role -> 403).
- Custom CSRF protection (`app/utils/csrf.py`) on every POST; logout is POST-only.
- Session safety: random secret key stored in `instance/secret.key` (created on first run), HttpOnly + SameSite cookies, session cleared at login/logout, open-redirect protection for `?next=`.
- `run.py` starts the server on 127.0.0.1:5000 and creates the database with sample data automatically if it is empty.
- `requirements.txt` created (Flask, Flask-Login, Werkzeug).

### Files created or modified
Created: requirements.txt, run.py, app/extensions.py, app/routes/{auth,dashboard}.py, app/services/auth_service.py,
app/utils/{csrf,security,decorators,validators}.py, app/templates/{base.html,auth/login.html,dashboard/index.html,errors/error.html},
app/static/css/app.css, tests/test_auth.py
Modified: app/__init__.py (create_app), app/db.py (get_db/close_db), app/models/user.py (Flask-Login members), PROJECT_PROGRESS.md

### Tests
61 tests pass (25 database + 36 authentication). Removing the role check and the CSRF check on purpose makes 6 tests fail, so the tests do detect broken protection.
Live check: started `run.py` in a fresh copy with no database -> sample data created automatically, browser-style login worked, log shows server on 127.0.0.1 only.

### Decisions
- Custom CSRF instead of Flask-WTF (approved by user). Flask-Login 0.6.3 installed from the uploaded wheel.
- `User` implements the Flask-Login members by hand instead of `UserMixin` (UserMixin's read-only `is_active` conflicts with the `is_active` database column).
- Home page `/` is a TEMPORARY welcome page; the real dashboard comes in Phase 4. The CSS in `app.css` is temporary; Phase 4 switches to Bootstrap 5.
- Test accounts unchanged: admin / Admin@123, staff / Staff@123, sara.staff / Staff@123.

### Problems / incomplete
- None found in Phase 3. No user-management screen (create/disable users) yet; optional, can be added later (admin only).
- Not run on Windows: needs a real Windows check in Phase 9 (start.bat).

### How to run
    pip install -r requirements.txt
    python run.py            (then open http://127.0.0.1:5000)
    python -m unittest discover -s tests -v

---

## Phase 4 - Completed (layout, sidebar, navbar, dashboard)
- **Layout:** dark sidebar (fixed on large screens, slide-in menu on phones/tablets), top bar with page title, date and user menu (name, role badge, log out), consistent orange/dark gym identity, restyled login page and error pages.
- **Offline libraries:** Bootstrap 5.3.3, Bootstrap Icons 1.11.1, Chart.js 4.6.2 stored in `app/static/vendor/` (no CDN, no internet needed).
- **Dashboard (all numbers from the database):** total / active / expired+inactive members, subscriptions expiring soon, total revenue (+ this month); charts: monthly revenue (12 months), membership status, active subscriptions by plan; tables: expiring in 7 days, recent payments, recent registrations. Empty database handled.
- **Reusable pieces for later phases:** confirmation dialog (`<form data-confirm="Delete?">`), flash messages (auto-hide), `status_badge` and `stat_card` macros, display filters (`money`, `amount`, `fmt_date`, `label`, `days_left_text`, `initials`), one shared member-status SQL (`app/services/member_status.py`).
- **Sidebar never has dead links:** each item appears only when its page exists, so Members, Trainers, Plans, Subscriptions, Payments and Reports appear automatically as later phases add them.

### Files created or modified
Created: app/services/{member_status,dashboard_service}.py, app/utils/{formatting,navigation}.py,
app/templates/{layout,plain,_flashes,_macros}.html, app/static/js/{app,dashboard}.js, app/static/images/favicon.svg,
app/static/vendor/** (Bootstrap, Bootstrap Icons, Chart.js, README.txt), tests/{helpers,test_dashboard}.py
Modified: app/__init__.py, app/routes/dashboard.py, app/utils/constants.py, app/templates/{base,auth/login,dashboard/index,errors/error}.html, app/static/css/app.css

### Definitions used by the dashboard (reports in Phase 7 will reuse them)
- Member status: **active** = a subscription covers today; **expired** = had subscriptions but none covers today; **inactive** = never subscribed (or only a future-dated subscription).
- **Expiring soon** = a current subscription ending within 7 days that has NOT already been renewed (no later subscription).
- **Revenue** = money actually received (payments table), not the price of subscriptions.

### Tests
- 84 automated tests pass (25 database + 36 authentication + 23 dashboard). Dashboard numbers are re-calculated independently in Python and compared with the SQL results. Deliberately breaking the "renewed" rule and the status SQL makes 3 tests fail.
- Browser check with headless Chromium (not part of the shipped project): 27 checks passed - no sideways scrolling or overflowing cards at 390/768/1024/1200/1366/1920 px, sidebar visible/hidden correctly, 3 charts drawn, no console errors, revenue card equals SUM(payments), user menu, auto-hiding message, confirmation dialog (cancel and confirm), logout, protected pages, 404 page.
- Fresh-folder test: copied the project to a new folder with no database -> server created sample data, login worked, dashboard and all 8 static files loaded.

### Problems / incomplete
- Names on the dashboard are plain text; they become links to member pages in Phase 5.
- No user-management screen yet (optional). Not yet run on Windows (Phase 9).
- The sample database dates are generated on the day the seed script runs; the final database will be regenerated just before packaging in Phase 9.

### How to run
    pip install -r requirements.txt
    python run.py            (then open http://127.0.0.1:5000)
    python -m unittest discover -s tests -v

---

## Phase 5 - Completed (Members, Trainers, Membership Plans)
- **Members:** list with search (name, phone, membership ID) + filters (status, trainer) + pagination (15 per page, filters kept between pages); add, edit, view (profile, subscription history with balances, payment history), delete. Membership ID (GYM-0001...) is created automatically.
- **Trainers:** list with search + status filter and member counts; detail page with assigned members; add, edit, delete (admin only).
- **Membership plans:** card view of all plans (price, duration, active/inactive, how many valid now / sold); create, edit, activate/deactivate, delete (admin only).
- **Validation (server side, with a message under each field and the typed values kept):** required fields, names (letters only), phone (7-15 digits, spaces/dashes accepted and cleaned), email, gender, dates (valid, not in the future), age 12-100, notes length, plan duration 1-1095 days, price > 0 with max 2 decimals, duplicate phone/email/plan name (case-insensitive), trainer must exist and be active.
- **Rules:** a member with subscriptions cannot be deleted; a plan that was ever sold cannot be deleted (deactivate instead); deleting a trainer keeps their members (they become "no trainer"); editing a plan never changes subscriptions already sold.
- **Roles:** staff can view everything and add/edit members; only admins can delete members and add/edit/delete trainers and plans. Staff opening an admin page gets a 403 page; buttons they cannot use are hidden.
- **Safety:** every POST needs the CSRF token; deletes are POST-only with a confirmation dialog; a database error shows a friendly page instead of crashing.
- The dashboard names now link to the member pages; the sidebar shows Members, Trainers and Membership Plans automatically.

### Files created or modified
Created: app/routes/{members,trainers,plans}.py, app/services/{member_service,trainer_service,plan_service,errors}.py, app/utils/pagination.py,
app/templates/{_form_macros,_pagination}.html, app/templates/members/{index,form,detail}.html, app/templates/trainers/{index,form,detail}.html,
app/templates/plans/{index,form}.html, tests/{test_validators,test_members,test_trainers_plans}.py
Modified: app/__init__.py, app/utils/{validators,formatting}.py, app/services/dashboard_service.py, app/templates/dashboard/index.html,
app/static/css/app.css, app/static/js/app.js, tests/helpers.py, tests/test_dashboard.py

### Tests
- 189 automated tests pass (Phase 2-4: 84, new: 105). Every test gets its own copy of the sample database. They cover search/filter results against independent calculations, every validation rule, duplicate detection, role permissions (admin / staff / anonymous), CSRF, delete rules, XSS escaping, SQL-injection-style text, bad page numbers and the database-error page.
- Deliberately breaking 5 rules (open management to staff, allow deleting members with history, remove duplicate-phone check, case-sensitive plan names, phone-search-from-digits) made tests fail each time; one weak test was found this way and tightened.
- Headless-browser check (not shipped): 26 checks passed - search, auto-submitting filters, pagination, form errors, add/edit/delete with confirmation dialog, plan create/deactivate/delete, staff read-only views and 403 pages, no sideways scrolling on any new page at 390/768/1024/1366 px, no JS errors.
- Fresh-folder test: new folder without a database -> sample data created, staff login worked, all new pages loaded.

### Decisions
- Membership status filter has three values: Active, Expired, Inactive (never subscribed) - same rule as the dashboard.
- Phone search ignores spaces and dashes only when the search text looks like a phone number.
- The "Membership" column shows "Valid until ..." (active), "Ended ..." (expired) or "No subscription yet".
- Members cannot be marked inactive by hand: status always comes from subscriptions (so it cannot go out of date).

### Problems / incomplete
- None found in Phase 5. Subscriptions and payments can only be viewed per member for now; creating them is Phase 6.
- No user-management screen (optional). Not yet run on Windows (Phase 9).

### How to run
    pip install -r requirements.txt
    python run.py            (then open http://127.0.0.1:5000)
    python -m unittest discover -s tests -v

---

## Phase 6 - Completed (Subscriptions and Payments)
- **Subscriptions list:** status chips with live counts (Active = valid today, Expiring soon, Upcoming, Expired), search by member (name/phone/ID), filters for plan and payment (balance to pay / fully paid), pagination that keeps the filters; each row shows period, status, price, paid and balance.
- **New subscription:** choose member (type-to-filter list), plan and start date; the end date is calculated from the plan (start + duration - 1) and previewed live; optional first payment taken in the same step (all-or-nothing).
- **Renew:** one click from the list, subscription page or member page; same member and plan, starting the day after the member's last subscription ends (or today); plan/date can be changed; staff and admin can renew.
- **Subscription page:** status, days left, price/paid/balance and its payments; Record payment, Renew, and (admin) Delete.
- **Payments:** history with search by member and filters for method and date range, total of all matching payments, pagination; record payment (subscription list shows only those with a balance, amount pre-filled); admin can correct or delete a payment.
- **Money safety:** payments of a subscription can never exceed its price (checked when the form is submitted and again inside a locked database transaction, so two people paying at the same moment cannot overpay); price and end date always come from the plan in the database, never from the browser; amounts accept at most 2 decimals; payment date cannot be in the future or before the member joined.
- **Date safety:** a member can never have two subscriptions that overlap; start date not before the member joined and at most 1 year ahead.
- **Roles:** staff and admin: create, renew, record payments, view. Admin only: delete subscriptions (only without payments), correct and delete payments.
- Member page has a "New subscription" button and links to each subscription; dashboard has "View all" links.

### Files created or modified
Created: app/routes/{subscriptions,payments}.py, app/services/{subscription_service,payment_service}.py, app/utils/search.py,
app/templates/subscriptions/{index,form,detail}.html, app/templates/payments/{index,form}.html,
app/static/js/{forms,subscription_form,payment_form}.js, tests/{test_subscriptions,test_payments}.py
Modified: app/__init__.py, app/db.py (write_transaction), app/services/member_status.py (subscription status in SQL), app/services/{member_service,trainer_service}.py (shared search helper),
app/templates/members/detail.html, app/templates/dashboard/index.html, app/static/css/app.css, tests/test_dashboard.py

### Tests
- 272 automated tests pass (Phase 2-5: 189, new: 83). They include: SQL status equals the Python status rule for every subscription on 11 different "today" dates; all list filters compared with independent calculations; end dates for every plan; overlap rules at the exact boundary days; price tampering; all-or-nothing creation (a database trigger makes the payment fail, and no subscription is left behind); overpayment by one cent; instalments with cents (133.33 + 133.33 + 133.34); double click; **two simultaneous payments for the same balance (exactly one succeeds)**; role permissions, CSRF; a complete workflow from new member to payments checked against dashboard, lists and member page.
- Mutation checks (deliberately broken code): without the database write lock, without the overpayment check, without the overlap check, with an off-by-one end date, with staff allowed to delete payments, with the price taken from the browser - each made tests fail. One test (the concurrency test) first passed even without the lock; it was rewritten with a short pause so the race always happens, and now fails when the lock is removed.
- Headless-browser check (not shipped): 34 checks passed - chips and filters, type-to-filter member list, live end-date preview, creating, paying, renewing and correcting through the real screens, confirmation dialog, staff view and 403 page, no sideways scrolling on any Phase 6 page at 390/768/1024/1366 px, no JS errors.
- Fresh-folder test: copied to a new folder without a database -> sample data created, staff login worked, all new pages and scripts loaded.

### Decisions
- The "Active" chip/filter means valid today and includes expiring-soon subscriptions (the row badge still says "Expiring soon").
- Renew is offered on a member's latest subscription only (an already renewed one does not show it).
- Subscriptions are not editable (only created, renewed, deleted); mistakes are fixed by deleting the payments and then the subscription (admin).
- No discount field: the price is always the plan price at the time of purchase.
- A payment cannot be moved to another subscription; delete it and record a new one.

### Problems / incomplete
- None found in Phase 6.
- Not yet run on Windows (Phase 9). No user-management screen (optional).

### How to run
    pip install -r requirements.txt
    python run.py            (then open http://127.0.0.1:5000)
    python -m unittest discover -s tests -v

---

## Phase 7 - Completed (Search, Filtering, Reports and Charts)
- **Reports & Statistics page** (sidebar "Reports") with two reports, shown as tabs:
  - **Membership report** (staff and admin): KPI cards (total, active, expired, never subscribed, renewal rate), charts (membership status, new members per month, active subscriptions by plan, active members per trainer), two action lists (subscriptions **expiring within 7/14/30 days** that are not renewed; members who **lapsed during the last 30/60/90 days**), extra statistics, and a "how the numbers are calculated" note.
  - **Revenue report** (admin only): period chosen with quick buttons (This month, Last month, Last 3 months, Last 12 months, This year, All time) or custom dates; KPI cards (total revenue, number and average of payments, comparison with the previous period, best month, outstanding balances); charts (monthly revenue, revenue by payment method, revenue by plan); monthly summary table with totals and month-to-month change; largest outstanding balances.
- **Export:** members list as CSV (all / active / expired / never subscribed); revenue as CSV (monthly summary, or every payment in the period). Files open correctly in Excel (UTF-8 with BOM, Arabic names work) and are protected against "CSV injection" (cells starting with =, @, +cmd... get a leading apostrophe).
- **Print / Save as PDF** button on both reports (print layout hides menus and buttons).
- **Search and filtering overall:** members (name/phone/ID + status + trainer), subscriptions (member + status + plan + payment), payments (member + method + date range), trainers (search + status), plans (status) - plus a quick "Find a member" box in the top bar.
- Reports share their queries with the dashboard (status counts, expiring subscriptions), so the numbers always agree.
- The period comparison is only shown as a percentage when the previous period is fully covered by recorded payments; otherwise the card says "Not comparable" (the sample data starts about 13 months ago, so a 12-month comparison would be misleading).
- Bad periods (start after end, future end date, impossible dates, more than 10 years) never break the page: a message is shown and the last 12 months are used.

### Files created or modified
Created: app/routes/reports.py, app/services/report_service.py, app/utils/csv_export.py, app/templates/reports/{_tabs,membership,revenue}.html, app/static/js/reports.js, tests/test_reports.py
Modified: app/__init__.py, app/services/{member_status,dashboard_service}.py (shared queries), app/utils/{dates,formatting}.py, app/templates/layout.html (quick search), app/static/css/app.css (tabs, print styles), tests/test_dashboard.py

### Tests
- 326 automated tests pass (Phase 2-6: 272, new: 54). Every report figure is recalculated independently in plain Python from the raw tables: status counts, expiring and lapsed lists for every window, renewal rate, new members per month, plan and trainer charts, revenue totals / counts / averages / largest payment for many periods (including single days, month boundaries and an empty period), monthly zero-filling, month-to-month change, previous-period comparison, share by method and plan, outstanding balances, agreement with the dashboard, all quick periods on awkward dates (month ends, January, leap day, year ends), invalid periods, CSV contents, CSV injection and Arabic text, staff/admin/anonymous permissions, an empty database, and malicious plan names in the chart data.
- Mutation checks (deliberately broken code) were caught for: end date of the period excluded, renewed members listed as expiring, renewal-rate window removed, Revenue report open to staff, previous period shifted, last month missing from the monthly list, CSV protection disabled, wrong "last month" preset. One mutation (lapsed list ignoring members with a booked next subscription) first survived because the sample data had no such member; a test with exactly that situation (and a control member) was added.
- Headless-browser check (not shipped): 22 checks passed - all 7 charts drawn, window selectors, quick and custom periods, bad period message, real CSV downloads (members, monthly summary, payments), print view (sidebar/top bar/buttons hidden) and PDF generation, staff view (no Revenue tab, 403 on revenue pages and CSV), no sideways scrolling at 390/768/1024/1366 px, no JS errors.
- Fresh-folder test: copied to a new folder without a database -> sample data created, admin login worked, both reports, both CSV exports and the script loaded.

### Decisions
- Revenue = payments received (not subscription prices); outstanding balances are not limited to the chosen period.
- "Expiring" ignores members who already booked a next subscription; "Lapsed" ignores members with a current or future subscription.
- Revenue report is admin-only (financial information); the Membership report and its member CSV are available to staff.
- CSV is used instead of Excel (.xlsx) so no extra library is needed; Excel opens CSV directly. PDF is produced with the browser's Print / Save as PDF.

### Problems / incomplete
- None found in Phase 7.
- Not yet run on Windows (Phase 9). No user-management screen (optional).

### How to run
    pip install -r requirements.txt
    python run.py            (then open http://127.0.0.1:5000)
    python -m unittest discover -s tests -v

---

## Phase 8 - Completed (testing, bug fixes, role verification, user management)

### New feature: user management (admin only) - requested by the user
- **Users page** (sidebar "Users"): list of accounts with role, status and how much each recorded; create account, edit name/role/active state, **set a new password** for another user, **disable / enable** (with confirmation dialog). Accounts are never deleted (payments keep the name of who recorded them).
- **Everyone can change their own password** (user menu, top right): current password required.
- **Safety rules:** the system always keeps at least one active administrator; you cannot disable yourself or change your own role; usernames are unique ignoring case; password rules (8+ characters, a letter and a digit, not a common password, not equal to the username); passwords are hashed and never sent back to the browser.
- **Sessions are bound to the password:** resetting or changing a password signs out every other session of that user at once; disabling an account or changing its role also takes effect immediately.
- **Login throttle:** 5 wrong passwords for the same user within 5 minutes block further attempts for a few minutes (message shown); a correct login clears the counter.

### Bugs found and fixed by the Phase 8 tests
1. **Crash on huge numbers** (`/members/99999999999999999999` or a form field with a 20-digit id returned HTTP 500 because SQLite cannot store such integers). Fixed with a bounded `<int:...>` URL converter and one safe `parse_id()` used for every id taken from forms and query strings.
2. **"Digits" that are not 0-9** (such as ², ٣, ①) are now rejected as ids; Arabic-Indic and Persian digits typed in phone numbers, durations, prices and amounts are converted to normal digits (also in search).
3. **Inconsistent history through the member edit form:** the join date could be moved after the member's first subscription or payment (found by the randomised monkey test). It is now refused with a clear message.
4. **Login sessions lasted 31 days;** now 12 hours.
5. **Accessibility gaps:** icon-only "clear filters" links had no accessible name, two search boxes had no label, a disabled field was not linked to its label. Fixed.
6. **Inline JavaScript** (`onclick` on the Print buttons) replaced by a script handler so a strict Content-Security-Policy could be enabled.
7. **Code hygiene:** unused imports removed; docstrings added to the public functions (now 90 %+ documented).

### Security hardening added
Content-Security-Policy (only our own files may run or load; no inline scripts, no external resources, no framing), Permissions-Policy, request size limit (1 MB) with a friendly 413 page, 12-hour session cookies, safe error pages (no stack traces or SQL in any error), login throttling, password-bound sessions.

### Role verification
`tests/permission_matrix.py` is the single table of who may do what. `tests/test_permissions.py` sends **every route x every role** (anonymous, staff, admin, 52 route/method combinations x 3) to the real application with a fresh database each time and checks the answer against the table, that refused requests change nothing, that every POST route rejects a missing/wrong CSRF token, that POST-only routes refuse GET, and that **no route can exist that is missing from the table**. `docs/PERMISSIONS.md` is generated from the same table.

### Files created or modified
Created: app/routes/users.py, app/services/user_service.py, app/utils/throttle.py, app/templates/users/{index,form,password}.html, app/templates/auth/change_password.html,
tests/{permission_matrix,test_permissions,test_users,test_robustness,test_security,test_html_quality,test_code_quality,test_monkey,perf_check}.py, scripts/make_permissions_doc.py, docs/PERMISSIONS.md
Modified: app/__init__.py (bounded integers, headers, limits, limiter), app/models/user.py + app/extensions.py (password-bound sessions), app/routes/auth.py (throttle, change password), app/utils/{validators,search,navigation}.py, app/services/{member,payment,subscription}_service.py, app/routes/payments.py, templates (layout, accessibility labels, print buttons), app/static/js/app.js, docstrings across app/

### Tests - 415 automated tests pass (Phase 2-7: 327, new in Phase 8: 88)
- **Robustness (fuzzing):** every page with ~16 query parameters x ~70 hostile values (SQL, HTML, NUL bytes, emoji, 20 000-character strings, huge numbers, odd digits); every form with all fields and with one field at a time; odd addresses; wrong content types. Quick mode runs by default; the full run is `GYM_FULL_FUZZ=1 python -m unittest tests.test_robustness` (about 2 minutes, passed).
- **Monkey test:** 3 seeds x 220 random actions (valid, invalid, forbidden; admin and staff) through the real routes; every 20 actions it checks the invariants: database integrity and foreign keys, no overlapping subscriptions, no overpaid subscription, payment/subscription dates after the join date, unique member ids, at least one active admin, dashboard and report numbers equal to the data.
- **Security:** headers on every response type, CSP strictness, no inline scripts/handlers or external URLs on any page, every POST form has a CSRF token, cookie flags, expired session cookies refused, passwords never in pages or in the database file in clear text, error pages do not reveal internals, no secret key in source.
- **HTML quality:** every page has a language, title, exactly one h1, unique ids, labelled fields, named buttons and links, table headers.
- **Code quality gate:** no unused imports, no debug leftovers or absolute paths, **every SQL statement uses placeholders** (an automatic check allows only our own SQL constants inside f-strings), no template can switch off escaping, every template is used, every referenced static file exists, requirements match the imports, no secret.key shipped.
- **User management:** 43 tests (rules, sessions, passwords, throttle with a fake clock).
- **Mutation checks** (deliberately broken code, each caught): users.toggle open to staff, last-admin rule removed, self-disable allowed, sessions not bound to the password, login throttle off, bounded URL integers removed, ID parser loosened, CSP header removed, join-date rule removed.
- **Performance** (`python tests/perf_check.py`): with ~3 000 members, ~5 000 subscriptions and ~3 000 payments every page answers in under 50 ms (the heaviest, the member drop-down of the new-subscription form, 40 ms).
- **Browser checks** (headless Chromium, not shipped): Phase 8 - 24 checks passed (strict CSP blocks nothing on 17 pages, charts work under the CSP, Print button, creating / resetting / disabling users with the confirmation dialog, sessions signed out, own password change, lockout message, responsive layout). The Phase 5-7 browser scripts were re-run; only their outdated sidebar expectation differs (the menu now also lists Users).
- **Fresh-folder test:** copied to a new folder without a database -> sample data and secret key created, admin login worked, new pages and security headers present.

### Known limitations (documented honestly)
- Login sessions are client-side signed cookies: logging out in one browser does not cancel a cookie someone copied before; such a cookie stops working after 12 hours or after the password changes.
- The login throttle is kept in memory (restarting the server clears it).
- Flask's built-in development server is used (appropriate for one computer; it prints a warning).
- Not yet run on Windows: the batch file and Windows behaviour are tested in Phase 9.

### How to run the checks
    python -m unittest discover -s tests -v        (all tests)
    GYM_FULL_FUZZ=1 python -m unittest tests.test_robustness        (full fuzzing)
    python tests/perf_check.py                      (large-database timing)
    python scripts/make_permissions_doc.py          (regenerate docs/PERMISSIONS.md)

---

## Phase 9 - Completed (documentation and packaging)

### Deliverables (all inside the project folder)
| Deliverable | File |
|---|---|
| Complete source code + SQLite database with sample data | whole folder, `instance/gym.db` |
| ERD (tables, PK, FK, relationships, delete rules) | `docs/ERD.png`, `docs/ERD.svg` (generated from the real schema by `scripts/make_erd.py`) |
| Project documentation (38 pages) | `docs/Gym_Management_System_Documentation.docx` and `.pdf` |
| Default test accounts and credentials | documentation section 2.3, `README.md` |
| AI tools usage documentation | documentation section 9, `docs/AI_USAGE.md` |
| Demo plan for the 2-3 minute video | documentation Appendix C, `docs/DEMO_PLAN.md` |
| Code guide for the individual evaluation | `docs/CODE_GUIDE.md` |
| Who may do what | `docs/PERMISSIONS.md` (generated from the test matrix) |
| Start scripts | `start.bat` (Windows), `reset_sample_data.bat`, `start.sh` (Linux/macOS) |
| Release ZIP builder | `python scripts/make_release_zip.py` (leaves out `.venv`, bytecode, `instance/secret.key`) |
| README for non-technical users | `README.md` |

### Documentation content (course checklist section 10)
Title, team members with Edu IDs and practical sections (Nourhan Gamal Mohamed 25101862 / 29, Nour Khaled Abdelhameed 25101748 / 29, Heba Elsayed Eid 25101316 / 30, Jana Mohamed Adly Hassanein 25101381 / 9), project idea and description, technology stack and Python's role, architecture, database description (6 tables, columns, constraints, relationships, delete rules, calculated values, sample data), functional description with 11 screenshots, search / filtering / reports, security and validation, **team roles with assigned coding tasks** (proposed distribution: core app + members / trainers / plans; subscriptions + payments + dashboard; database + ERD + reports; authentication + security + users + testing + packaging), AI tools usage, testing, requirements compliance checklist, user guide, limitations, appendices (permission matrix of all 52 route/method combinations, file map, demo plan).
The team roles section is a proposal made on the team's behalf ("to be distributed as appropriate"); it can be edited in the Word file before submission.

### start.bat (Windows) - what it does
1. Finds Python 3.10+ (`py -3` or `python`) - clear instructions if missing. 2. Creates `.venv` inside the folder if needed. 3. Installs the packages if needed (first start only; from a `wheels` folder if present, otherwise from the internet) - clear message if it fails. 4. `run.py --check`: verifies the packages, creates the database with sample data if it is missing, reports a damaged database in plain words. 5. Starts the server on 127.0.0.1:5000 and opens the browser; if the port is already used it says so. Every failure ends with a message and `pause`. Only relative paths (`%~dp0`) are used.

### Tests - 434 automated tests pass
Phase 9 added 19 tests: `test_launcher.py` (run.py --check creates a missing database and never overwrites an existing one, damaged database gives a clear message and is left untouched, port check, localhost binding, start.sh syntax, README content, documented accounts exist), batch-file and packaging tests in `test_code_quality.py` (ASCII, Windows line endings, balanced blocks, every required step present, no personal paths; the release script leaves out `.venv`, bytecode and `instance/secret.key`; the secret key is created on the first start, never shipped), and `test_documentation.py` (8 tests: required files exist, the Word file contains every team member / Edu ID / section / account / required section heading, every database table is described, the test count quoted in the document equals the real number, the PDF matches the Word file, the ERD matches the schema).
The complete suite (434 tests) was run in two halves from the unzipped release, after the program had been started once: all OK.

### Bug found by the final different-folder run (fixed)
Running the full suite from the unzipped release failed one test ("sample data has a partly paid subscription"). Cause: the sample-data generator makes random choices that shift slightly with the calendar date, so on about **half of all dates** (including the day of the check) no subscription had an unpaid balance - the "Balance to pay" filter and the outstanding-balances table would have been empty in an evaluator's demo. Fix: `seed_database.py` now guarantees at least 3 partly paid subscriptions on any date. New test `TestSampleDataOnAnyDate` checks 12 dates over 4 years (partly paid, upcoming, expiring soon, active, expired, recent registrations, never subscribed, no overpayment); a sweep of 134 dates over 13 months found no missing scenario. A related finding: a guard that failed when `instance/secret.key` existed was wrong (the key is correctly created at the first start); the check moved into `scripts/make_release_zip.py`, which leaves the key, `.venv` and bytecode out of the ZIP.

### Final verification from a different folder
The final ZIP was unzipped into a new folder, the environment created, `start.sh` (the Linux twin of `start.bat`) run: packages found, database check passed, server started on 127.0.0.1, login worked, a second start reported that the program is already running; the launcher and documentation tests were run inside the unzipped copy.

### What could NOT be verified here
`start.bat` could not be executed (no Windows in the development environment). Its syntax rules are checked by an automatic test, every action it performs is exercised through `run.py --check` / `start.sh`, but it must be double-clicked once on a Windows computer. Checklist for that first run: (1) install Python 3.10+ with "Add python.exe to PATH"; (2) double-click `start.bat`; (3) wait for the browser; (4) log in as admin / Admin@123; (5) close the window; double-click again - it should start in a few seconds.

### How to rebuild the documentation
    python scripts/make_erd.py                                   (needs Graphviz)
    python scripts/documentation/collect_facts.py facts.json     then the node script scripts/documentation/build.js (needs the npm package docx)
