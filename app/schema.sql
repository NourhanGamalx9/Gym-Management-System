-- =====================================================================
-- Gym Management System - SQLite schema
--
-- * Dates are stored as ISO text 'YYYY-MM-DD' (SQLite has no DATE type).
--   The CHECK "date(x) IS x" rejects impossible dates such as 2026-02-30.
-- * Foreign keys are enforced because app/db.py runs
--   PRAGMA foreign_keys = ON on every connection.
-- * Subscription STATUS is not stored: it is calculated from the dates
--   (see app/utils/dates.py) so it can never become out of date.
--
-- Relationships
--   trainers 1 --- * members
--   members  1 --- * subscriptions * --- 1 membership_plans
--   subscriptions 1 --- * payments
--   users 1 --- * subscriptions (created_by), users 1 --- * payments (received_by)
-- =====================================================================

-- Staff and admin accounts that can log in.
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,                      -- never the plain password
    full_name     TEXT    NOT NULL CHECK (length(trim(full_name)) > 0),
    role          TEXT    NOT NULL CHECK (role IN ('admin', 'staff')),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Gym trainers.
CREATE TABLE IF NOT EXISTS trainers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name     TEXT NOT NULL CHECK (length(trim(first_name)) > 0),
    last_name      TEXT NOT NULL CHECK (length(trim(last_name)) > 0),
    phone          TEXT NOT NULL UNIQUE CHECK (length(trim(phone)) > 0),
    email          TEXT UNIQUE,                          -- optional (NULL allowed)
    specialization TEXT NOT NULL CHECK (length(trim(specialization)) > 0),
    hire_date      TEXT NOT NULL CHECK (date(hire_date) IS hire_date),
    is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- Gym members. member_code is the "membership ID" from the original nour.py.
-- Membership status is NOT a column: it is derived from the subscriptions.
CREATE TABLE IF NOT EXISTS members (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    member_code   TEXT NOT NULL UNIQUE CHECK (length(trim(member_code)) > 0),
    first_name    TEXT NOT NULL CHECK (length(trim(first_name)) > 0),
    last_name     TEXT NOT NULL CHECK (length(trim(last_name)) > 0),
    phone         TEXT NOT NULL UNIQUE CHECK (length(trim(phone)) > 0),
    email         TEXT UNIQUE,                           -- optional (NULL allowed)
    gender        TEXT NOT NULL CHECK (gender IN ('male', 'female')),
    date_of_birth TEXT CHECK (date_of_birth IS NULL OR date(date_of_birth) IS date_of_birth),
    join_date     TEXT NOT NULL CHECK (date(join_date) IS join_date),
    trainer_id    INTEGER,                               -- optional assigned trainer
    notes         TEXT,
    -- If a trainer is deleted, their members stay but become unassigned.
    FOREIGN KEY (trainer_id) REFERENCES trainers (id) ON DELETE SET NULL
);

-- Plans that can be sold (e.g. Monthly, Annual).
CREATE TABLE IF NOT EXISTS membership_plans (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    duration_days INTEGER NOT NULL CHECK (duration_days BETWEEN 1 AND 1095),
    price         REAL    NOT NULL CHECK (price > 0),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- A member buying (or renewing) a plan for a date range.
-- price_at_purchase keeps the price that was charged, so later price changes
-- to the plan do not rewrite old revenue figures.
CREATE TABLE IF NOT EXISTS subscriptions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id         INTEGER NOT NULL,
    plan_id           INTEGER NOT NULL,
    start_date        TEXT    NOT NULL CHECK (date(start_date) IS start_date),
    end_date          TEXT    NOT NULL CHECK (date(end_date) IS end_date),
    price_at_purchase REAL    NOT NULL CHECK (price_at_purchase > 0),
    created_by        INTEGER,
    CHECK (end_date >= start_date),
    -- RESTRICT: a member or plan that has subscriptions cannot be deleted.
    FOREIGN KEY (member_id)  REFERENCES members (id)          ON DELETE RESTRICT,
    FOREIGN KEY (plan_id)    REFERENCES membership_plans (id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users (id)            ON DELETE SET NULL
);

-- Money received for a subscription (one subscription can have several
-- payments, e.g. instalments).
CREATE TABLE IF NOT EXISTS payments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    subscription_id INTEGER NOT NULL,
    amount          REAL    NOT NULL CHECK (amount > 0),
    payment_date    TEXT    NOT NULL CHECK (date(payment_date) IS payment_date),
    method          TEXT    NOT NULL CHECK (method IN ('cash', 'card', 'bank_transfer', 'mobile_wallet')),
    received_by     INTEGER,
    -- RESTRICT: a subscription with payments cannot be deleted (keeps financial history).
    FOREIGN KEY (subscription_id) REFERENCES subscriptions (id) ON DELETE RESTRICT,
    FOREIGN KEY (received_by)     REFERENCES users (id)         ON DELETE SET NULL
);

-- Indexes for the columns used most in searches, filters and reports.
CREATE INDEX IF NOT EXISTS idx_members_name           ON members (last_name, first_name);
CREATE INDEX IF NOT EXISTS idx_members_trainer        ON members (trainer_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_member   ON subscriptions (member_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_plan     ON subscriptions (plan_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_end_date ON subscriptions (end_date);
CREATE INDEX IF NOT EXISTS idx_payments_subscription  ON payments (subscription_id);
CREATE INDEX IF NOT EXISTS idx_payments_date          ON payments (payment_date);
