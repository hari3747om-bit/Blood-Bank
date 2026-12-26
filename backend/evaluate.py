"""Prints the three results from the 'How We Will Test the Models' slide.
Run:  python evaluate.py      (uses a temporary demo database)"""
import os, random, tempfile
from math import ceil

os.environ["BLOODBANK_DB"] = os.path.join(tempfile.mkdtemp(), "eval.db")
import db, planner
from ml import DemandModel, DonorModel
from seed import seed

seed()
history = db.rows(db.connect(), "SELECT * FROM demand")
donor, demand = DonorModel().metrics, DemandModel(history).metrics
print("Donor ranking   :", donor)
print("Demand forecast :", demand)


def simulate(transfer, weeks=26, seed_=3):
    """Weekly simulation of red cells at three banks."""
    rnd = random.Random(seed_)
    stock = {b: [] for b in (1, 2, 3)}       # days of life left, per unit
    expired = unmet = 0
    mean = {1: 30, 2: 18, 3: 24}
    for _ in range(weeks):
        for b in stock:                      # collections do not match demand bank by bank
            supply = {1: 38, 2: 13, 3: 24}[b] + rnd.randint(-5, 5)
            stock[b] += [rnd.randint(14, 42) for _ in range(supply)]
        if transfer:
            as_keys = {(b, "B+", "Red cells"): v for b, v in stock.items()}
            fc = {(b, "B+", "Red cells"): mean[b] for b in stock}
            for m in planner.plan([1, 2, 3], as_keys, fc, lambda a, b: 8):
                stock[m["from_bank"]].sort()
                moving = [d for d in stock[m["from_bank"]] if d >= planner.MIN_LIFE][: m["qty"]]
                for d in moving:
                    stock[m["from_bank"]].remove(d)
                    stock[m["to_bank"]].append(d)
        for b in stock:
            want = max(0, ceil(rnd.gauss(mean[b], 4)))
            stock[b].sort()
            unmet += max(0, want - len(stock[b]))
            stock[b] = [d - 7 for d in stock[b][want:]]
            expired += sum(1 for d in stock[b] if d <= 0)
            stock[b] = [d for d in stock[b] if d > 0]
    return expired, unmet


for label, flag in (("Without transfers", False), ("With transfers   ", True)):
    e, u = simulate(flag)
    print(f"{label}: {e} units expired, {u} units of demand unmet (simulation)")
