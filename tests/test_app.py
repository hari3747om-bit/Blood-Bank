"""End-to-end checks.  Run from the project folder:  python tests/test_app.py"""
import os, sys, tempfile
from datetime import date
from pathlib import Path

os.environ["BLOODBANK_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))
from fastapi.testclient import TestClient
import app as server
import rules

assert rules.compatible("O-", "AB+", "Red cells") and not rules.compatible("A+", "A-", "Red cells")
assert rules.compatible("AB+", "O-", "Plasma") and not rules.compatible("O+", "A+", "Plasma")
assert rules.issue_order("O-", "B+") > rules.issue_order("O+", "B+") > rules.issue_order("B+", "B+")

with TestClient(server.app) as c:
    def login(role):
        r = c.post("/api/login", json={"email": f"{role}@demo.in", "password": "demo1234"})
        assert r.status_code == 200, r.text
        return {"Authorization": "Bearer " + r.json()["token"]}

    def ok(r):
        assert r.status_code == 200, f"{r.url} {r.status_code} {r.text}"
        return r.json()

    admin, bank, hosp, donor = map(login, ["admin", "bank", "hospital", "donor"])
    assert c.get("/api/inventory").status_code == 401
    assert c.get("/api/inventory", headers=donor).status_code == 403
    assert c.post("/api/login", json={"email": "admin@demo.in", "password": "nope"}).status_code == 401
    assert len(ok(c.get("/api/search?grp=B%2B"))) == 3

    for path in ["dashboard", "inventory", "forecast", "models", "transfers", "camps", "requests", "audit"]:
        ok(c.get("/api/" + path, headers=admin))
    for path in ["dashboard", "inventory", "forecast", "requests"]:
        ok(c.get("/api/" + path, headers=bank))

    req = ok(c.post("/api/requests", headers=hosp, json={"grp": "B+", "component": "Red cells", "units": 2,
                                                        "urgency": "critical"}))
    assert req["alerted"] > 0
    masked = ok(c.get(f"/api/requests/{req['id']}/donors", headers=hosp))
    assert all(d["phone"] is None for d in masked)

    mine = [a for a in ok(c.get("/api/me", headers=donor))["alerts"] if a["request_status"] == "open"]
    assert mine, "the demo donor should be alerted"
    ok(c.post(f"/api/alerts/{mine[0]['id']}?answer=accepted", headers=donor))
    seen = ok(c.get(f"/api/requests/{req['id']}/donors", headers=hosp))
    assert seen[0]["status"] == "accepted" and seen[0]["phone"]

    assert ok(c.post(f"/api/requests/{req['id']}/issue", headers=bank))["fulfilled"]
    assert c.post(f"/api/requests/{req['id']}/issue", headers=bank).status_code == 400

    assert ok(c.post("/api/transfers/plan", headers=admin))["moves"] > 0
    moves = ok(c.get("/api/transfers", headers=bank))
    story = next(t for t in moves if t["grp"] == "B+" and t["component"] == "Red cells" and "Kengeri" in t["to_name"])
    ok(c.post(f"/api/transfers/{story['id']}?action=approve", headers=bank))
    assert next(t for t in ok(c.get("/api/transfers", headers=bank)) if t["id"] == story["id"])["status"] == "proposed"
    ok(c.post(f"/api/transfers/{story['id']}?action=approve", headers=login("bank2")))
    assert next(t for t in ok(c.get("/api/transfers", headers=bank)) if t["id"] == story["id"])["status"] == "approved"

    ok(c.post("/api/inventory", headers=bank, json={"grp": "A+", "component": "Platelets",
                                                    "collected": date.today().isoformat(), "qty": 3}))
    ok(c.post("/api/camps", headers=bank, json={"title": "Today camp", "date": date.today().isoformat(),
                                                "place": "Hall", "slots": 1}))
    camp = next(x for x in ok(c.get("/api/camps", headers=bank)) if x["title"] == "Today camp")
    ok(c.post(f"/api/camps/{camp['id']}/book", headers=donor))
    booking = ok(c.get(f"/api/camps/{camp['id']}/bookings", headers=bank))[0]
    ok(c.post(f"/api/appointments/{booking['id']}/attended", headers=bank))
    assert not ok(c.get("/api/me", headers=donor))["eligible"]

    new = ok(c.post("/api/register", json={"name": "New Person", "email": "new@x.in", "password": "longpassword",
                                           "grp": "O+", "dob": "2003-01-01", "sex": "F", "weight": 55,
                                           "phone": "9999999999", "area": "Kengeri", "lat": 12.9, "lng": 77.48,
                                           "consent": True}))
    assert new["role"] == "donor"
print("All tests passed")
