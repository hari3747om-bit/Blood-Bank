"""Creates the demo database. All organisations and people here are made up."""
import random
from datetime import date, timedelta

import db
from rules import GROUPS, SHELF_DAYS, interval_days

PASSWORD = __import__("os").environ.get("DEMO_PASSWORD", "demo1234")
SHARE = [0.36, 0.03, 0.22, 0.02, 0.27, 0.02, 0.07, 0.01]  # rough group mix
BANKS = [("Demo Blood Bank Jayanagar", "Jayanagar", 12.9299, 77.5826),
         ("Demo Blood Bank Kengeri", "Kengeri", 12.9081, 77.4872),
         ("Demo Blood Bank Indiranagar", "Indiranagar", 12.9719, 77.6412)]
HOSPITALS = [("Demo City Hospital", "Banashankari", 12.9255, 77.5468),
             ("Demo Trauma Centre", "Vijayanagar", 12.9756, 77.5354)]
AREAS = [("Jayanagar", 12.9299, 77.5826), ("Banashankari", 12.9255, 77.5468), ("Kengeri", 12.9081, 77.4872),
         ("Vijayanagar", 12.9756, 77.5354), ("Indiranagar", 12.9719, 77.6412), ("BTM Layout", 12.9166, 77.6101)]
FIRST = "Asha Ravi Meena Arjun Kavya Imran Divya Suresh Nisha Kiran Farah Manoj Sneha Vikram Anita Rahul".split()
LAST = "Rao Gowda Khan Shetty Nair Reddy Das Iyer".split()


def seed():
    if db.DB_PATH.exists():
        return False
    rnd = random.Random(42)
    today = date.today()
    con = db.connect()
    con.executescript(db.SCHEMA)
    pw = db.hash_password(PASSWORD)

    def org(name, kind, area, lat, lng):
        return con.execute("INSERT INTO orgs(name,kind,area,lat,lng) VALUES(?,?,?,?,?)",
                           (name, kind, area, lat, lng)).lastrowid

    def user(email, role, name, org_id=None):
        return con.execute("INSERT INTO users(email,pw,role,name,org_id) VALUES(?,?,?,?,?)",
                           (email, pw, role, name, org_id)).lastrowid

    banks = [org(n, "bank", a, la, ln) for n, a, la, ln in BANKS]
    hospitals = [org(n, "hospital", a, la, ln) for n, a, la, ln in HOSPITALS]
    user("admin@demo.in", "admin", "Portal Admin")
    for i, b in enumerate(banks):
        user("bank@demo.in" if i == 0 else f"bank{i + 1}@demo.in", "bank", f"{BANKS[i][1]} Officer", b)
    for i, h in enumerate(hospitals):
        user("hospital@demo.in" if i == 0 else f"hospital{i + 1}@demo.in", "hospital", f"{HOSPITALS[i][1]} Desk", h)

    for i in range(160):
        demo = i == 0
        name = "Demo Donor" if demo else f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"
        uid = user("donor@demo.in" if demo else f"donor{i}@demo.in", "donor", name)
        area, la, ln = AREAS[0] if demo else rnd.choice(AREAS)
        sex = "M" if demo else rnd.choice("MF")
        donations = 6 if demo else rnd.choices(range(0, 13), [3, 4, 4, 3, 3, 2, 2, 1, 1, 1, 1, 1, 1])[0]
        last = first = None
        if donations:
            ago = 130 if demo else int(rnd.expovariate(1 / 250)) + 20
            last = today - timedelta(days=ago)
            first = last - timedelta(days=(donations - 1) * rnd.randint(interval_days(sex), 240))
        con.execute("INSERT INTO donors VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)", (
            uid, "B+" if demo else rnd.choices(GROUPS, SHARE)[0],
            date(rnd.randint(1970, 2006), rnd.randint(1, 12), rnd.randint(1, 28)).isoformat(), sex,
            rnd.randint(48, 90), f"90000{i:05d}", area,
            la + rnd.uniform(-.012, .012), ln + rnd.uniform(-.012, .012),
            first and first.isoformat(), last and last.isoformat(), donations))

    # one year of simulated daily demand with weekly, seasonal and growth patterns
    rate = {"Red cells": 3.2, "Platelets": 1.6, "Plasma": 1.1}
    size = [1.3, 0.8, 1.0]
    week = [1.25, 1.1, 1.0, 1.0, 1.15, 0.85, 0.65]
    demand = []
    for back in range(365, 0, -1):
        day = today - timedelta(days=back)
        for bi, b in enumerate(banks):
            for comp, base in rate.items():
                season = 1.0
                if comp == "Platelets" and day.month in (8, 9, 10, 11):  # dengue months
                    season = 1.9
                if day.month in (4, 5):
                    season *= 1.2
                for g, share in zip(GROUPS, SHARE):
                    mean = base * size[bi] * share * week[day.weekday()] * season * (1 + (365 - back) / 2000)
                    # Poisson draw
                    u, k, p = rnd.random(), 0, 2.718281828 ** -mean
                    total = p
                    while u > total and k < 30:
                        k += 1
                        p *= mean / k
                        total += p
                    demand.append((day.isoformat(), b, g, comp, k))
    con.executemany("INSERT INTO demand VALUES(?,?,?,?,?)", demand)

    def add_units(bank, grp, comp, qty, days_left):
        expires = today + timedelta(days=days_left)
        collected = expires - timedelta(days=SHELF_DAYS[comp])
        con.executemany("INSERT INTO units(bank_id,grp,component,collected,expires) VALUES(?,?,?,?,?)",
                        [(bank, grp, comp, collected.isoformat(), expires.isoformat())] * qty)

    for bi, b in enumerate(banks):
        for comp, base in rate.items():
            for g, share in zip(GROUPS, SHARE):
                for _ in range(max(1, round(base * size[bi] * share * 8 * rnd.uniform(.5, 1.3)))):
                    life = SHELF_DAYS[comp]
                    add_units(b, g, comp, 1, rnd.randint(1, min(life, 40)))
    # the demo story: Jayanagar has spare B+ close to expiry, Kengeri is short of it
    con.execute("DELETE FROM units WHERE grp='B+' AND component='Red cells' AND bank_id IN (?,?)", banks[:2])
    add_units(banks[0], "B+", "Red cells", 16, 9)
    add_units(banks[0], "B+", "Red cells", 6, 30)
    add_units(banks[1], "B+", "Red cells", 2, 20)

    for n, (title, offset) in enumerate([("Campus Donation Drive", 6), ("Community Blood Camp", 15)]):
        con.execute("INSERT INTO camps(bank_id,title,date,place,slots) VALUES(?,?,?,?,?)",
                    (banks[n], title, (today + timedelta(days=offset)).isoformat(), BANKS[n][1], 50))
    db.log(con, "system", "seed", "Demo data created")
    con.commit()
    con.close()
    return True


if __name__ == "__main__":
    print("Created demo database" if seed() else f"{db.DB_PATH} already exists (delete it to reset)")
