"""Create the SQLite database and fill it with realistic sample data.

Run from the project root:
    python scripts/seed_database.py            create instance/gym.db (refuses to overwrite)
    python scripts/seed_database.py --reset    delete the old database and rebuild it
    python scripts/seed_database.py --today 2026-11-28   build the data "as of" a given date

All dates are generated RELATIVE to today, so there are always members who
are active, expiring soon, or expired, whenever the script is run.
The random generator uses a fixed seed: same code = same people and choices.
"""
import argparse
import random
import sys
from collections import namedtuple
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

# Make "app" and "config" importable when the script is run directly.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.db import connect, database_has_data, init_db  # noqa: E402
from app.models.user import hash_password  # noqa: E402
from app.utils.constants import PAYMENT_METHODS  # noqa: E402
from app.utils.dates import subscription_end_date, subscription_status  # noqa: E402
from config import Config  # noqa: E402

RANDOM_SEED = 2026

# ---------------------------------------------------------------------------
# Fixed reference data
# ---------------------------------------------------------------------------
# (username, password, full name, role) - documented in the README.
USERS = [
    ("admin", "Admin@123", "Gym Administrator", "admin"),
    ("staff", "Staff@123", "Reception Staff", "staff"),
    ("sara.staff", "Staff@123", "Sara Mahmoud", "staff"),
]

Plan = namedtuple("Plan", "id name duration price active weight")
# weight = how often the plan is chosen when generating history.
PLANS = [
    Plan(1, "Monthly Basic", 30, 400, 1, 40),
    Plan(2, "Student Monthly", 30, 300, 1, 15),
    Plan(3, "Quarterly", 90, 1050, 1, 25),
    Plan(4, "Semi-Annual", 180, 1900, 1, 10),
    Plan(5, "Annual", 365, 3400, 1, 10),
    Plan(6, "Summer Special", 60, 600, 0, 0),  # discontinued: only in old history
]
ACTIVE_PLANS = [p for p in PLANS if p.active]
SUMMER_PLAN = PLANS[5]

# (first, last, phone, email, specialization, years_ago_hired, is_active)
TRAINERS = [
    ("Mostafa", "Kamel", "01012345601", "mostafa.kamel@example.com", "Strength & Conditioning", 6, 1),
    ("Dina", "Farouk", "01112345602", "dina.farouk@example.com", "Cardio & Weight Loss", 5, 1),
    ("Amr", "Soliman", "01212345603", "amr.soliman@example.com", "CrossFit", 4, 1),
    ("Yasmin", "Hegazy", "01512345604", "yasmin.hegazy@example.com", "Yoga & Mobility", 3, 1),
    ("Tarek", "Badawy", "01012345605", "tarek.badawy@example.com", "Boxing & MMA", 2, 1),
    ("Walid", "Ashour", "01112345606", None, "Bodybuilding", 7, 0),  # left the gym
]

FIRST_MALE = ["Ahmed", "Mohamed", "Mahmoud", "Omar", "Youssef", "Karim", "Hassan", "Ali",
              "Khaled", "Ibrahim", "Hossam", "Sherif", "Ramy", "Adel", "Islam", "Ziad",
              "Mazen", "Hany", "Samir", "Bassem"]
FIRST_FEMALE = ["Sara", "Mona", "Nour", "Fatma", "Aya", "Hana", "Mariam", "Salma", "Rania",
                "Heba", "Nada", "Esraa", "Menna", "Farah", "Laila", "Jana", "Rawan", "Doaa"]
LAST_NAMES = ["Hassan", "Ibrahim", "Abdelrahman", "Mansour", "Salem", "Nasser", "El-Sayed",
              "Fahmy", "Taha", "Gaber", "Khalil", "Shehata", "Zaki", "Mostafa", "Badr",
              "Ragab", "Morsi", "El-Gendy", "Abdelaziz", "Metwally", "Sabry", "Fouad",
              "Eissa", "Lotfy", "Hamed", "Saad", "Younis", "Emam"]
NOTES = ["Prefers evening sessions", "Referred by a friend", "Student - ID verified",
         "Prefers morning sessions", "Interested in personal training"]

# How many members of each kind to create (total = 40).
PROFILES = (
    ("active_long", 14),      # currently active, plenty of time left
    ("expiring", 7),          # ends within the next 7 days
    ("new_active", 5),        # joined in the last 10 days (recent registrations)
    ("expired_recent", 6),    # lapsed in the last 30 days
    ("expired_old", 4),       # lapsed long ago
    ("never_subscribed", 4),  # registered but never bought a plan
)
HISTORY_LIMIT_DAYS = 395  # about 13 months of history
MIN_PARTIALLY_PAID = 3    # subscriptions that still have a balance to pay, on ANY date (needed for demos, filters, reports)


# ---------------------------------------------------------------------------
# Helpers that build the data in memory
# ---------------------------------------------------------------------------
def pick_plan(rnd, end, earliest):
    """Choose a plan for a subscription ending on `end` (start must be >= earliest)."""
    def start_of(p):
        return end - timedelta(days=p.duration - 1)

    # Old summer subscriptions may use the now-discontinued summer plan.
    if end.month in (7, 8) and rnd.random() < 0.4 and start_of(SUMMER_PLAN) >= earliest:
        return SUMMER_PLAN
    candidates = [p for p in ACTIVE_PLANS if start_of(p) >= earliest]
    return rnd.choices(candidates, weights=[p.weight for p in candidates])[0]


def build_history(rnd, today, profile):
    """Return a chronological list of (plan, start, end) for one member.

    The LAST subscription is placed first (so its end date matches the
    profile), then earlier subscriptions are chained backwards in time.
    """
    earliest = today - timedelta(days=HISTORY_LIMIT_DAYS)

    if profile == "never_subscribed":
        return []

    if profile == "active_long":
        plan = rnd.choices(ACTIVE_PLANS, weights=[p.weight for p in ACTIVE_PLANS])[0]
        days_left = rnd.randint(8, plan.duration - 1)      # more than 7 -> not "expiring soon"
        end = today + timedelta(days=days_left)
        extra_before = rnd.randint(0, 5)
    elif profile == "expiring":
        plan = rnd.choices(ACTIVE_PLANS, weights=[p.weight for p in ACTIVE_PLANS])[0]
        end = today + timedelta(days=rnd.randint(0, 7))
        extra_before = rnd.randint(0, 4)
    elif profile == "new_active":
        plan = rnd.choice([p for p in ACTIVE_PLANS if p.id != 4])
        start = today - timedelta(days=rnd.randint(0, 10))
        return [(plan, start, subscription_end_date(start, plan.duration))]
    elif profile == "expired_recent":
        end = today - timedelta(days=rnd.randint(1, 30))
        plan = pick_plan(rnd, end, earliest)
        extra_before = rnd.randint(0, 4)
    else:  # expired_old
        end = today - timedelta(days=rnd.randint(45, 280))
        plan = pick_plan(rnd, end, earliest)
        extra_before = rnd.randint(0, 3)

    start = end - timedelta(days=plan.duration - 1)
    history = [(plan, start, end)]

    # Chain earlier subscriptions backwards; a gap of 0 days = renewed on time.
    for _ in range(extra_before):
        gap = 0 if rnd.random() < 0.65 else rnd.randint(2, 30)
        prev_end = history[0][1] - timedelta(days=1 + gap)
        if prev_end - timedelta(days=29) < earliest:  # not even a monthly plan fits
            break
        prev_plan = pick_plan(rnd, prev_end, earliest)
        prev_start = prev_end - timedelta(days=prev_plan.duration - 1)
        history.insert(0, (prev_plan, prev_start, prev_end))
    return history


def make_person_name(rnd, gender, used):
    """Pick a first/last name pair that has not been used yet."""
    firsts = FIRST_MALE if gender == "male" else FIRST_FEMALE
    while True:
        first, last = rnd.choice(firsts), rnd.choice(LAST_NAMES)
        if (first, last) not in used:
            used.add((first, last))
            return first, last


def make_phone(rnd, used):
    """Egyptian-style mobile number: 010/011/012/015 + 8 digits."""
    while True:
        phone = rnd.choice(["010", "011", "012", "015"]) + "".join(rnd.choice("0123456789") for _ in range(8))
        if phone not in used:
            used.add(phone)
            return phone


def build_members(rnd, today):
    """Create the member records (without ids/codes yet), with their history."""
    used_names = {(t[0], t[1]) for t in TRAINERS}
    used_phones = {t[2] for t in TRAINERS}
    used_emails = set()

    profile_list = [name for name, count in PROFILES for _ in range(count)]
    rnd.shuffle(profile_list)

    members = []
    never_count = 0
    for profile in profile_list:
        gender = rnd.choice(["male", "female"])
        first, last = make_person_name(rnd, gender, used_names)
        history = build_history(rnd, today, profile)

        if history:
            first_start = history[0][1]
            join_date = first_start - timedelta(days=0 if rnd.random() < 0.7 else rnd.randint(1, 5))
        else:
            # Members who never subscribed: one registered 2 days ago, the rest earlier.
            never_count += 1
            join_date = today - timedelta(days=2 if never_count == 1 else rnd.randint(20, 250))

        email = None
        if rnd.random() < 0.7:
            base = f"{first}.{last}".lower().replace("-", "")
            email = f"{base}@example.com"
            if email in used_emails:
                email = f"{base}{rnd.randint(2, 99)}@example.com"
            used_emails.add(email)

        dob = date(today.year - rnd.randint(18, 50), rnd.randint(1, 12), rnd.randint(1, 28))
        members.append({
            "profile": profile, "first": first, "last": last, "gender": gender,
            "phone": make_phone(rnd, used_phones), "email": email, "dob": dob,
            "join_date": join_date, "history": history,
            "trainer_id": rnd.choice([1, 2, 3, 4, 5]) if rnd.random() < 0.85 else None,
            "notes": rnd.choice(NOTES) if rnd.random() < 0.25 else None,
        })

    # Codes are given in order of joining: GYM-0001 is the oldest member.
    members.sort(key=lambda m: m["join_date"])
    for number, member in enumerate(members, start=1):
        member["id"] = number
        member["code"] = f"GYM-{number:04d}"
    return members


def old_price_factor(start, today):
    """Plans were cheaper earlier: old subscriptions keep the lower price they paid."""
    return 0.9 if start < today - timedelta(days=240) else 1.0


def build_subscriptions_and_payments(rnd, today, members, user_ids):
    """Turn each member's history into subscription + payment rows."""
    subscriptions, payments = [], []

    # Two "expiring" members renewed in advance -> a subscription that is still upcoming.
    renewed = 0
    for member in members:
        if member["profile"] == "expiring" and renewed < 2 and member["history"]:
            last_end = member["history"][-1][2]
            plan = rnd.choice([PLANS[0], PLANS[2]])
            start = last_end + timedelta(days=1)
            member["history"].append((plan, start, subscription_end_date(start, plan.duration)))
            renewed += 1

    for member in members:
        for plan, start, end in member["history"]:
            price = round(plan.price * old_price_factor(start, today) / 5) * 5
            subscriptions.append({
                "member_id": member["id"], "plan_id": plan.id,
                "start": start, "end": end, "price": price,
                "created_by": rnd.choice(user_ids),
            })

    # Natural ids: oldest subscription first.
    subscriptions.sort(key=lambda s: (s["start"], s["member_id"]))
    for number, sub in enumerate(subscriptions, start=1):
        sub["id"] = number

        if sub["start"] > today:
            # Early renewal: paid in full today, before the subscription starts.
            parts = [(today, sub["price"])]
        elif sub["price"] >= 1000 and rnd.random() < 0.35:
            # Paid in two instalments; a second instalment still in the future
            # is simply not recorded yet (the member has a balance to pay).
            first_date = min(sub["start"] + timedelta(days=rnd.randint(0, 2)), today)
            first_amount = round(sub["price"] * 0.5)
            parts = [(first_date, first_amount)]
            second_date = first_date + timedelta(days=rnd.randint(14, 45))
            if second_date <= today:
                parts.append((second_date, sub["price"] - first_amount))
        else:
            parts = [(min(sub["start"] + timedelta(days=rnd.randint(0, 2)), today), sub["price"])]

        for pay_date, amount in parts:
            payments.append({
                "subscription_id": sub["id"], "amount": amount, "date": pay_date,
                "method": rnd.choices(PAYMENT_METHODS, weights=[55, 20, 10, 15])[0],
                "received_by": rnd.choice(user_ids),
            })

    # The random choices above change a little with the calendar date, so on some dates no subscription
    # would have an unpaid balance. Guarantee a few: the newest fully paid subscriptions get a half payment.
    paid = {}
    for pay in payments:
        paid[pay["subscription_id"]] = paid.get(pay["subscription_id"], 0) + pay["amount"]
    unpaid = [sub for sub in subscriptions if paid.get(sub["id"], 0) < sub["price"] - 0.005]
    candidates = sorted((sub for sub in subscriptions
                         if today - timedelta(days=45) <= sub["start"] <= today and paid.get(sub["id"], 0) >= sub["price"] - 0.005),
                        key=lambda sub: (sub["start"], sub["id"]), reverse=True)
    for sub in candidates[:max(0, MIN_PARTIALLY_PAID - len(unpaid))]:
        keep = next(pay for pay in payments if pay["subscription_id"] == sub["id"])
        keep["amount"] = round(sub["price"] * 0.5)
        payments[:] = [pay for pay in payments if pay["subscription_id"] != sub["id"] or pay is keep]

    payments.sort(key=lambda p: (p["date"], p["subscription_id"]))
    return subscriptions, payments


# ---------------------------------------------------------------------------
# Writing to the database
# ---------------------------------------------------------------------------
def seed_database(db_path=None, today=None, reset=False):
    """Create the schema and insert all sample data. Returns a summary dict."""
    db_path = Path(db_path or Config.DATABASE_PATH)
    today = today or date.today()
    rnd = random.Random(RANDOM_SEED)

    if db_path.exists():
        if not reset and database_has_data(db_path):
            raise FileExistsError(f"{db_path} already contains data. Use --reset to rebuild it.")
        db_path.unlink()

    init_db(db_path)
    members = build_members(rnd, today)

    with closing(connect(db_path)) as conn:
        with conn:  # one transaction: either everything is saved or nothing
            for username, password, full_name, role in USERS:
                conn.execute(
                    "INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                    (username, hash_password(password), full_name, role),
                )
            user_ids = [row["id"] for row in conn.execute("SELECT id FROM users ORDER BY id")]

            for first, last, phone, email, spec, years, active in TRAINERS:
                hired = date(today.year - years, 3, 1)
                conn.execute(
                    "INSERT INTO trainers (first_name, last_name, phone, email, specialization, hire_date, is_active)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (first, last, phone, email, spec, hired.isoformat(), active),
                )

            for p in PLANS:
                conn.execute(
                    "INSERT INTO membership_plans (id, name, duration_days, price, is_active) VALUES (?, ?, ?, ?, ?)",
                    (p.id, p.name, p.duration, p.price, p.active),
                )

            for m in members:
                conn.execute(
                    "INSERT INTO members (id, member_code, first_name, last_name, phone, email, gender,"
                    " date_of_birth, join_date, trainer_id, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (m["id"], m["code"], m["first"], m["last"], m["phone"], m["email"], m["gender"],
                     m["dob"].isoformat(), m["join_date"].isoformat(), m["trainer_id"], m["notes"]),
                )

            subscriptions, payments = build_subscriptions_and_payments(rnd, today, members, user_ids)
            for s in subscriptions:
                conn.execute(
                    "INSERT INTO subscriptions (id, member_id, plan_id, start_date, end_date, price_at_purchase, created_by)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (s["id"], s["member_id"], s["plan_id"], s["start"].isoformat(), s["end"].isoformat(),
                     s["price"], s["created_by"]),
                )
            for p in payments:
                conn.execute(
                    "INSERT INTO payments (subscription_id, amount, payment_date, method, received_by) VALUES (?, ?, ?, ?, ?)",
                    (p["subscription_id"], p["amount"], p["date"].isoformat(), p["method"], p["received_by"]),
                )

    # Summary of what was created (also handy for checking the data).
    status_counts = {}
    for s in subscriptions:
        label = subscription_status(s["start"], s["end"], today)
        status_counts[label] = status_counts.get(label, 0) + 1
    return {
        "users": len(USERS), "trainers": len(TRAINERS), "plans": len(PLANS),
        "members": len(members), "subscriptions": len(subscriptions), "payments": len(payments),
        "revenue": sum(p["amount"] for p in payments), "subscription_status": status_counts,
        "today": today.isoformat(), "db_path": str(db_path),
    }


def main():
    parser = argparse.ArgumentParser(description="Create the gym database with sample data.")
    parser.add_argument("--reset", action="store_true", help="delete the existing database first")
    parser.add_argument("--db", help="database file (default: instance/gym.db)")
    parser.add_argument("--today", help="build the data as of this date (YYYY-MM-DD), for testing")
    args = parser.parse_args()

    today = date.fromisoformat(args.today) if args.today else None
    try:
        summary = seed_database(args.db, today=today, reset=args.reset)
    except FileExistsError as error:
        print(f"Nothing done: {error}")
        return 1

    print("Database created successfully.")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
