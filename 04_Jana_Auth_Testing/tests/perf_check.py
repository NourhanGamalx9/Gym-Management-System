"""Performance check on a LARGE gym (not run by the normal test suite).

    python tests/perf_check.py            builds a temporary database with ~3000 members and times every heavy page
"""
import random
import sys
import tempfile
import time
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.db import connect  # noqa: E402
from scripts.seed_database import seed_database  # noqa: E402
from tests.helpers import log_in  # noqa: E402

MEMBERS, TODAY = 3000, date.today()
PAGES = ["/", "/members/", "/members/?q=ali", "/members/?q=01012", "/members/?status=active&page=5", "/members/?status=expired", "/members/?trainer=none",
         "/members/1500", "/subscriptions/", "/subscriptions/?status=expiring_soon", "/subscriptions/?payment=unpaid&plan=2", "/subscriptions/?q=hassan",
         "/subscriptions/new", "/payments/", "/payments/?q=hassan&method=cash", "/payments/new", "/reports/", "/reports/?expiring=30&lapsed=90",
         "/reports/revenue", "/reports/revenue?preset=all", "/reports/membership.csv", "/reports/revenue.csv?preset=all", "/trainers/", "/plans/", "/users/"]


def build(path):
    seed_database(path, today=TODAY, reset=True)
    rnd = random.Random(7)
    names = [("Ali", "Hassan"), ("Sara", "Salem"), ("Omar", "Taha"), ("Hana", "Fahmy"), ("Nour", "Badr"), ("Karim", "Ragab")]
    with closing(connect(path)) as db, db:
        db.execute("DELETE FROM payments"); db.execute("DELETE FROM subscriptions"); db.execute("DELETE FROM members")
        for number in range(1, MEMBERS + 1):
            first, last = rnd.choice(names)
            join = TODAY - timedelta(days=rnd.randint(30, 900))
            db.execute("INSERT INTO members (id, member_code, first_name, last_name, phone, gender, join_date, trainer_id) VALUES (?,?,?,?,?,?,?,?)",
                       (number, f"GYM-{number:04d}", first, last, f"010{number:08d}", rnd.choice(["male", "female"]), join.isoformat(), rnd.choice([1, 2, 3, 4, 5, None])))
            start = join
            for _ in range(rnd.randint(0, 5)):
                plan = rnd.choice([(1, 30, 400), (3, 90, 1050), (5, 365, 3400)])
                end = start + timedelta(days=plan[1] - 1)
                if end > TODAY + timedelta(days=60):
                    break
                cur = db.execute("INSERT INTO subscriptions (member_id, plan_id, start_date, end_date, price_at_purchase, created_by) VALUES (?,?,?,?,?,1)",
                                 (number, plan[0], start.isoformat(), end.isoformat(), plan[2]))
                pay_day = min(start, TODAY)
                db.execute("INSERT INTO payments (subscription_id, amount, payment_date, method, received_by) VALUES (?,?,?,?,1)",
                           (cur.lastrowid, plan[2] * rnd.choice([1, 1, 1, .5]), pay_day.isoformat(), rnd.choice(["cash", "card"])))
                start = end + timedelta(days=1 + rnd.choice([0, 0, 5, 20]))


def main():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "big.db"
        build(path)
        app = create_app({"TESTING": True, "DATABASE": str(path), "SECRET_KEY": "perf"})
        client = app.test_client()
        log_in(client, "admin", "Admin@123")
        with closing(connect(path)) as db:
            counts = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("members", "subscriptions", "payments")]
        print(f"Database: {counts[0]} members, {counts[1]} subscriptions, {counts[2]} payments\n")
        slow = []
        for url in PAGES:
            started = time.perf_counter()
            response = client.get(url)
            seconds = time.perf_counter() - started
            flag = "  <-- SLOW" if seconds > 0.5 else ""
            print(f"{response.status_code}  {seconds * 1000:7.0f} ms  {len(response.data) // 1024:5d} KB  {url}{flag}")
            if seconds > 0.5:
                slow.append(url)
        print("\nAll pages under 0.5 s." if not slow else f"\n{len(slow)} slow page(s): {slow}")


if __name__ == "__main__":
    main()
