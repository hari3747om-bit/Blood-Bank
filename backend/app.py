"""Smart Blood Bank and Emergency Portal: REST API, also serves the built web UI."""
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import db
import planner
import rules
from ml import DemandModel, DonorModel
from seed import seed

RADIUS_KM = 15
models = {}


def train(con):
    models["donor"] = DonorModel()
    models["demand"] = DemandModel(db.rows(con, "SELECT * FROM demand"))
    models["forecast"] = models["demand"].forecast()


@asynccontextmanager
async def lifespan(_):
    seed()
    con = db.connect()
    train(con)
    con.close()
    yield


app = FastAPI(title="Smart Blood Bank and Emergency Portal", lifespan=lifespan)


def get_db():
    con = db.connect()
    try:
        expire_units(con)
        yield con
        con.commit()
    finally:
        con.close()


def expire_units(con):
    con.execute("UPDATE units SET status='expired' WHERE status='available' AND expires<?",
                (date.today().isoformat(),))
    con.commit()


def current_user(authorization: str = Header(""), con=Depends(get_db, scope="function")):
    token = authorization.removeprefix("Bearer ").strip()
    user = db.one(con, "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
                       "WHERE s.token=? AND s.expires>?", token, db.now())
    if not user:
        raise HTTPException(401, "Please sign in")
    user.pop("pw")
    return user


def need(*roles):
    def check(user=Depends(current_user)):
        if user["role"] not in roles:
            raise HTTPException(403, "Your account cannot do this")
        return user
    return check


def fail(message, code=400):
    raise HTTPException(code, message)


# ---------- accounts ----------
class Login(BaseModel):
    email: str
    password: str


class Register(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    email: str = Field(pattern=r"^\S+@\S+\.\S+$")
    password: str = Field(min_length=8)
    grp: str
    dob: date
    sex: str = Field(pattern="^[MF]$")
    weight: float = Field(ge=30, le=200)
    phone: str = Field(pattern=r"^\d{10}$")
    area: str
    lat: float
    lng: float
    consent: bool


def new_session(con, user_id):
    token = secrets.token_urlsafe(32)
    expires = (datetime.now() + timedelta(hours=12)).isoformat(timespec="seconds")
    con.execute("INSERT INTO sessions VALUES(?,?,?)", (token, user_id, expires))
    return token


@app.post("/api/login")
def login(body: Login, con=Depends(get_db, scope="function")):
    user = db.one(con, "SELECT * FROM users WHERE email=?", body.email.strip().lower())
    if not user or not db.check_password(body.password, user["pw"]):
        fail("Wrong email or password", 401)
    db.log(con, user["email"], "login")
    return {"token": new_session(con, user["id"]), "role": user["role"], "name": user["name"],
            "org_id": user["org_id"]}


@app.post("/api/register")
def register(body: Register, con=Depends(get_db, scope="function")):
    """Only donors can sign themselves up. Staff accounts are created by the admin."""
    if not body.consent:
        fail("Consent is needed to register as a donor")
    if body.grp not in rules.GROUPS:
        fail("Unknown blood group")
    email = body.email.strip().lower()
    try:
        uid = con.execute("INSERT INTO users(email,pw,role,name) VALUES(?,?,'donor',?)",
                          (email, db.hash_password(body.password), body.name)).lastrowid
    except sqlite3.IntegrityError:
        fail("That email is already registered")
    con.execute("INSERT INTO donors(user_id,grp,dob,sex,weight,phone,area,lat,lng) VALUES(?,?,?,?,?,?,?,?,?)",
                (uid, body.grp, body.dob.isoformat(), body.sex, body.weight, body.phone, body.area,
                 body.lat, body.lng))
    db.log(con, email, "register", "donor")
    return {"token": new_session(con, uid), "role": "donor", "name": body.name, "org_id": None}


@app.post("/api/logout")
def logout(authorization: str = Header(""), con=Depends(get_db, scope="function")):
    con.execute("DELETE FROM sessions WHERE token=?", (authorization.removeprefix("Bearer ").strip(),))
    return {"ok": True}


class Staff(BaseModel):
    name: str = Field(min_length=2)
    email: str = Field(pattern=r"^\S+@\S+\.\S+$")
    password: str = Field(min_length=8)
    org_id: int


@app.post("/api/staff")
def add_staff(body: Staff, user=Depends(need("admin")), con=Depends(get_db, scope="function")):
    org = db.one(con, "SELECT * FROM orgs WHERE id=?", body.org_id) or fail("Unknown organisation")
    try:
        con.execute("INSERT INTO users(email,pw,role,name,org_id) VALUES(?,?,?,?,?)",
                    (body.email.lower(), db.hash_password(body.password), org["kind"], body.name, org["id"]))
    except sqlite3.IntegrityError:
        fail("That email is already registered")
    db.log(con, user["email"], "staff added", body.email)
    return {"ok": True}


@app.get("/api/meta")
def meta(con=Depends(get_db, scope="function")):
    return {"groups": rules.GROUPS, "components": rules.COMPONENTS,
            "orgs": db.rows(con, "SELECT * FROM orgs")}


# ---------- search and inventory ----------
@app.get("/api/search")
def search(grp: str, component: str = "Red cells", lat: float = 12.9237, lng: float = 77.4987,
           con=Depends(get_db, scope="function")):
    """Public: live compatible stock per bank."""
    if grp not in rules.GROUPS or component not in rules.COMPONENTS:
        fail("Unknown blood group or component")
    out = []
    for bank in db.rows(con, "SELECT * FROM orgs WHERE kind='bank'"):
        counts = {}
        for u in db.rows(con, "SELECT grp, COUNT(*) n FROM units WHERE bank_id=? AND component=? "
                              "AND status='available' GROUP BY grp", bank["id"], component):
            if rules.compatible(u["grp"], grp, component):
                counts[u["grp"]] = u["n"]
        out.append({**bank, "km": rules.km(lat, lng, bank["lat"], bank["lng"]), "exact": counts.get(grp, 0),
                    "total": sum(counts.values()), "by_group": counts})
    return sorted(out, key=lambda b: (b["total"] == 0, b["km"]))


def own_bank(user, bank_id):
    if user["role"] == "bank":
        return user["org_id"]
    return bank_id or fail("Choose a blood bank")


@app.get("/api/inventory")
def inventory(user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    sql = ("SELECT bank_id,o.name bank,grp,component,expires,COUNT(*) qty FROM units "
           "JOIN orgs o ON o.id=bank_id WHERE status='available' {} "
           "GROUP BY bank_id,grp,component,expires ORDER BY expires")
    if user["role"] == "bank":
        return db.rows(con, sql.format("AND bank_id=?"), user["org_id"])
    return db.rows(con, sql.format(""))


class NewUnits(BaseModel):
    bank_id: int | None = None
    grp: str
    component: str
    collected: date
    qty: int = Field(ge=1, le=200)


@app.post("/api/inventory")
def add_units(body: NewUnits, user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    if body.grp not in rules.GROUPS or body.component not in rules.COMPONENTS:
        fail("Unknown blood group or component")
    expires = body.collected + timedelta(days=rules.SHELF_DAYS[body.component])
    if body.collected > date.today():
        fail("Collection date cannot be in the future")
    if expires < date.today():
        fail("These units have already expired")
    bank = own_bank(user, body.bank_id)
    if not db.one(con, "SELECT 1 x FROM orgs WHERE id=? AND kind='bank'", bank):
        fail("Unknown blood bank")
    con.executemany("INSERT INTO units(bank_id,grp,component,collected,expires) VALUES(?,?,?,?,?)",
                    [(bank, body.grp, body.component, body.collected.isoformat(), expires.isoformat())] * body.qty)
    db.log(con, user["email"], "stock added", f"{body.qty} x {body.grp} {body.component}")
    return {"ok": True}


class Discard(BaseModel):
    bank_id: int
    grp: str
    component: str
    expires: str


@app.post("/api/inventory/discard")
def discard(body: Discard, user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    """Removes one unit (damaged, failed screening)."""
    bank = own_bank(user, body.bank_id)
    n = con.execute("UPDATE units SET status='discarded' WHERE id=(SELECT id FROM units WHERE bank_id=? AND grp=? "
                    "AND component=? AND expires=? AND status='available' LIMIT 1)",
                    (bank, body.grp, body.component, body.expires)).rowcount
    if not n:
        fail("No such unit", 404)
    db.log(con, user["email"], "unit discarded", f"{body.grp} {body.component}")
    return {"ok": True}


# ---------- requests and emergency alerts ----------
class NewRequest(BaseModel):
    grp: str
    component: str
    units: int = Field(ge=1, le=20)
    urgency: str = Field(pattern="^(routine|urgent|critical)$")
    note: str = Field("", max_length=200)
    hospital_id: int | None = None


def nearby_stock(con, hospital, grp, component):
    return sum(b["total"] for b in search(grp, component, hospital["lat"], hospital["lng"], con)
               if b["km"] <= RADIUS_KM)


def ranked_donors(con, request, hospital, limit):
    """Rules decide who MAY be asked; the model only decides the order."""
    out = []
    for d in db.rows(con, "SELECT d.*,u.name FROM donors d JOIN users u ON u.id=d.user_id WHERE available=1"):
        distance = rules.km(hospital["lat"], hospital["lng"], d["lat"], d["lng"])
        if (distance > RADIUS_KM or not rules.compatible(d["grp"], request["grp"], request["component"])
                or not rules.eligibility(d)[0]):
            continue
        if db.one(con, "SELECT 1 x FROM alerts WHERE request_id=? AND donor_id=?", request["id"], d["user_id"]):
            continue
        out.append((d, models["donor"].score(d), distance))
    out.sort(key=lambda x: (rules.issue_order(x[0]["grp"], request["grp"]), -x[1], x[2]))
    return out[:limit]


def send_alerts(con, request):
    hospital = db.one(con, "SELECT * FROM orgs WHERE id=?", request["hospital_id"])
    chosen = ranked_donors(con, request, hospital, max(5, request["units"] * 4))
    for donor, score, distance in chosen:
        con.execute("INSERT INTO alerts(request_id,donor_id,score,km,created) VALUES(?,?,?,?,?)",
                    (request["id"], donor["user_id"], score, distance, db.now()))
    return len(chosen)


def load_request(con, rid, user):
    r = db.one(con, "SELECT * FROM requests WHERE id=?", rid) or fail("Request not found", 404)
    if user["role"] == "hospital" and r["hospital_id"] != user["org_id"]:
        fail("That request belongs to another hospital", 403)
    return r


@app.post("/api/requests")
def create_request(body: NewRequest, user=Depends(need("hospital", "admin")), con=Depends(get_db, scope="function")):
    if body.grp not in rules.GROUPS or body.component not in rules.COMPONENTS:
        fail("Unknown blood group or component")
    hid = user["org_id"] if user["role"] == "hospital" else body.hospital_id
    hospital = db.one(con, "SELECT * FROM orgs WHERE id=? AND kind='hospital'", hid) or fail("Choose a hospital")
    rid = con.execute("INSERT INTO requests(hospital_id,grp,component,units,urgency,note,created) "
                      "VALUES(?,?,?,?,?,?,?)", (hid, body.grp, body.component, body.units, body.urgency,
                                                body.note, db.now())).lastrowid
    stock = nearby_stock(con, hospital, body.grp, body.component)
    alerted = 0
    if stock < body.units or body.urgency == "critical":
        alerted = send_alerts(con, load_request(con, rid, user))
    db.log(con, user["email"], "request raised", f"#{rid} {body.units} x {body.grp} {body.component}")
    return {"id": rid, "stock_nearby": stock, "alerted": alerted}


@app.get("/api/requests")
def list_requests(user=Depends(need("hospital", "bank", "admin")), con=Depends(get_db, scope="function")):
    where, args = ("WHERE r.hospital_id=?", [user["org_id"]]) if user["role"] == "hospital" else ("", [])
    out = db.rows(con, f"SELECT r.*,o.name hospital FROM requests r JOIN orgs o ON o.id=r.hospital_id {where} "
                       "ORDER BY (r.status!='open'), r.id DESC LIMIT 60", *args)
    for r in out:
        r["alerted"] = db.one(con, "SELECT COUNT(*) n FROM alerts WHERE request_id=?", r["id"])["n"]
        r["accepted"] = db.one(con, "SELECT COUNT(*) n FROM alerts WHERE request_id=? AND status='accepted'",
                               r["id"])["n"]
        if user["role"] == "bank" and r["status"] == "open":
            r["can_issue"] = len(issuable(con, user["org_id"], r))
    return out


def issuable(con, bank_id, request):
    units = [u for u in db.rows(con, "SELECT * FROM units WHERE bank_id=? AND component=? AND status='available'",
                                bank_id, request["component"])
             if rules.compatible(u["grp"], request["grp"], request["component"])]
    units.sort(key=lambda u: (rules.issue_order(u["grp"], request["grp"]), u["expires"]))
    return units[: request["units"] - request["issued"]]


@app.post("/api/requests/{rid}/issue")
def issue(rid: int, user=Depends(need("bank")), con=Depends(get_db, scope="function")):
    con.execute("BEGIN IMMEDIATE")  # stops two people issuing the same unit
    r = load_request(con, rid, user)
    if r["status"] != "open":
        fail("This request is already closed")
    chosen = issuable(con, user["org_id"], r)
    if not chosen:
        fail("You have no compatible units")
    con.executemany("UPDATE units SET status='issued', request_id=? WHERE id=?", [(rid, u["id"]) for u in chosen])
    total = r["issued"] + len(chosen)
    done = total >= r["units"]
    con.execute("UPDATE requests SET issued=?, status=?, closed=? WHERE id=?",
                (total, "fulfilled" if done else "open", db.now() if done else None, rid))
    db.log(con, user["email"], "units issued", f"#{rid}: {', '.join(u['grp'] for u in chosen)}")
    return {"issued": len(chosen), "fulfilled": done}


@app.post("/api/requests/{rid}/alert")
def alert(rid: int, user=Depends(need("hospital", "admin")), con=Depends(get_db, scope="function")):
    r = load_request(con, rid, user)
    if r["status"] != "open":
        fail("This request is already closed")
    n = send_alerts(con, r)
    db.log(con, user["email"], "donors alerted", f"#{rid}: {n}")
    return {"alerted": n}


@app.post("/api/requests/{rid}/close")
def close(rid: int, status: str, user=Depends(need("hospital", "admin")), con=Depends(get_db, scope="function")):
    r = load_request(con, rid, user)
    if status not in ("fulfilled", "cancelled") or r["status"] != "open":
        fail("This request cannot be changed")
    con.execute("UPDATE requests SET status=?, closed=? WHERE id=?", (status, db.now(), rid))
    db.log(con, user["email"], f"request {status}", f"#{rid}")
    return {"ok": True}


@app.get("/api/requests/{rid}/donors")
def request_donors(rid: int, user=Depends(need("hospital", "admin")), con=Depends(get_db, scope="function")):
    load_request(con, rid, user)
    out = db.rows(con, "SELECT a.score,a.km,a.status,d.grp,u.name,d.phone FROM alerts a "
                       "JOIN donors d ON d.user_id=a.donor_id JOIN users u ON u.id=a.donor_id "
                       "WHERE request_id=? ORDER BY (a.status!='accepted'), a.score DESC", rid)
    for n, row in enumerate(out, 1):
        if row["status"] != "accepted":  # contact details are shared only after the donor accepts
            row["name"], row["phone"] = f"Donor {n}", None
    return out


# ---------- donor ----------
def donor_row(con, uid):
    return db.one(con, "SELECT d.*,u.name FROM donors d JOIN users u ON u.id=d.user_id WHERE user_id=?", uid)


@app.get("/api/me")
def me(user=Depends(need("donor")), con=Depends(get_db, scope="function")):
    d = donor_row(con, user["id"])
    ok, reason, nxt = rules.eligibility(d)
    alerts = db.rows(con, "SELECT a.id,a.status,a.km,r.grp,r.component,r.urgency,r.status request_status,"
                          "o.name hospital,o.area FROM alerts a JOIN requests r ON r.id=a.request_id "
                          "JOIN orgs o ON o.id=r.hospital_id WHERE a.donor_id=? ORDER BY a.id DESC LIMIT 20", user["id"])
    history = db.rows(con, "SELECT a.id,c.title,c.date,c.place,a.status FROM appointments a "
                           "JOIN camps c ON c.id=a.camp_id WHERE a.donor_id=? ORDER BY c.date DESC", user["id"])
    return {**d, "eligible": ok, "reason": reason, "next_date": nxt, "alerts": alerts, "appointments": history}


@app.post("/api/me/availability")
def availability(available: bool, user=Depends(need("donor")), con=Depends(get_db, scope="function")):
    con.execute("UPDATE donors SET available=? WHERE user_id=?", (int(available), user["id"]))
    return {"ok": True}


@app.post("/api/alerts/{aid}")
def respond(aid: int, answer: str, user=Depends(need("donor")), con=Depends(get_db, scope="function")):
    a = db.one(con, "SELECT a.*,r.status request_status FROM alerts a JOIN requests r ON r.id=a.request_id "
                    "WHERE a.id=? AND donor_id=?", aid, user["id"]) or fail("Alert not found", 404)
    if answer not in ("accepted", "declined") or a["request_status"] != "open":
        fail("This alert is closed")
    if answer == "accepted" and not rules.eligibility(donor_row(con, user["id"]))[0]:
        fail("You are not eligible to donate right now")
    con.execute("UPDATE alerts SET status=? WHERE id=?", (answer, aid))
    db.log(con, user["email"], f"alert {answer}", f"#{a['request_id']}")
    return {"ok": True}


# ---------- camps ----------
class Camp(BaseModel):
    title: str = Field(min_length=3, max_length=80)
    date: date
    place: str = Field(min_length=2, max_length=80)
    slots: int = Field(ge=1, le=1000)
    bank_id: int | None = None


@app.get("/api/camps")
def camps(user=Depends(current_user), con=Depends(get_db, scope="function")):
    return db.rows(con, "SELECT c.*,o.name bank,(SELECT COUNT(*) FROM appointments WHERE camp_id=c.id) booked "
                        "FROM camps c JOIN orgs o ON o.id=c.bank_id ORDER BY date")


@app.post("/api/camps")
def add_camp(body: Camp, user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    if body.date < date.today():
        fail("Choose a future date")
    con.execute("INSERT INTO camps(bank_id,title,date,place,slots) VALUES(?,?,?,?,?)",
                (own_bank(user, body.bank_id), body.title, body.date.isoformat(), body.place, body.slots))
    db.log(con, user["email"], "camp scheduled", body.title)
    return {"ok": True}


@app.post("/api/camps/{cid}/book")
def book(cid: int, user=Depends(need("donor")), con=Depends(get_db, scope="function")):
    con.execute("BEGIN IMMEDIATE")
    c = db.one(con, "SELECT * FROM camps WHERE id=?", cid) or fail("Camp not found", 404)
    day = date.fromisoformat(c["date"])
    if day < date.today():
        fail("This camp is over")
    ok, reason, _ = rules.eligibility(donor_row(con, user["id"]), day)
    if not ok:
        fail(reason)
    if db.one(con, "SELECT COUNT(*) n FROM appointments WHERE camp_id=?", cid)["n"] >= c["slots"]:
        fail("No slots left")
    try:
        con.execute("INSERT INTO appointments(camp_id,donor_id) VALUES(?,?)", (cid, user["id"]))
    except sqlite3.IntegrityError:
        fail("You have already booked this camp")
    return {"ok": True}


@app.get("/api/camps/{cid}/bookings")
def bookings(cid: int, user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    camp_of(con, cid, user)
    return db.rows(con, "SELECT a.id,a.status,u.name,d.grp,d.phone FROM appointments a JOIN users u ON u.id=a.donor_id "
                        "JOIN donors d ON d.user_id=a.donor_id WHERE camp_id=?", cid)


def camp_of(con, cid, user):
    c = db.one(con, "SELECT * FROM camps WHERE id=?", cid) or fail("Camp not found", 404)
    if user["role"] == "bank" and c["bank_id"] != user["org_id"]:
        fail("That camp belongs to another blood bank", 403)
    return c


@app.post("/api/appointments/{aid}/attended")
def attended(aid: int, user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    """Records the donation and adds one red cell unit to stock."""
    a = db.one(con, "SELECT * FROM appointments WHERE id=?", aid) or fail("Booking not found", 404)
    c = camp_of(con, a["camp_id"], user)
    if a["status"] == "attended":
        fail("Already recorded")
    if c["date"] > date.today().isoformat():
        fail("The camp has not happened yet")
    d = donor_row(con, a["donor_id"])
    con.execute("UPDATE appointments SET status='attended' WHERE id=?", (aid,))
    con.execute("UPDATE donors SET donations=donations+1, last_donation=?, first_donation=COALESCE(first_donation,?) "
                "WHERE user_id=?", (c["date"], c["date"], a["donor_id"]))
    expires = date.fromisoformat(c["date"]) + timedelta(days=rules.SHELF_DAYS["Red cells"])
    con.execute("INSERT INTO units(bank_id,grp,component,collected,expires) VALUES(?,?,'Red cells',?,?)",
                (c["bank_id"], d["grp"], c["date"], expires.isoformat()))
    db.log(con, user["email"], "donation recorded", f"camp {c['id']}")
    return {"ok": True}


# ---------- forecast, transfers, dashboard ----------
def bank_stock(con):
    stock = {}
    today = date.today()
    for u in db.rows(con, "SELECT * FROM units WHERE status='available'"):
        key = (u["bank_id"], u["grp"], u["component"])
        stock.setdefault(key, []).append((date.fromisoformat(u["expires"]) - today).days)
    return stock


@app.get("/api/forecast")
def forecast(user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    stock = bank_stock(con)
    names = {o["id"]: o["name"] for o in db.rows(con, "SELECT * FROM orgs")}
    return [{"bank_id": b, "bank": names[b], "grp": g, "component": c, "forecast": v,
             "stock": len(stock.get((b, g, c), []))}
            for (b, g, c), v in models["forecast"].items()
            if user["role"] == "admin" or b == user["org_id"]]


@app.post("/api/transfers/plan")
def make_plan(user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    orgs = {o["id"]: o for o in db.rows(con, "SELECT * FROM orgs WHERE kind='bank'")}

    def distance(a, b):
        return rules.km(orgs[a]["lat"], orgs[a]["lng"], orgs[b]["lat"], orgs[b]["lng"])

    moves = planner.plan(list(orgs), bank_stock(con), models["forecast"], distance)
    con.execute("DELETE FROM transfers WHERE status='proposed' AND ok_from=0 AND ok_to=0")
    pending = {(t["from_bank"], t["to_bank"], t["grp"], t["component"])
               for t in db.rows(con, "SELECT * FROM transfers WHERE status='proposed'")}
    for m in moves:
        if (m["from_bank"], m["to_bank"], m["grp"], m["component"]) not in pending:
            con.execute("INSERT INTO transfers(from_bank,to_bank,grp,component,qty,km,created) VALUES(?,?,?,?,?,?,?)",
                        (m["from_bank"], m["to_bank"], m["grp"], m["component"], m["qty"], m["km"], db.now()))
    db.log(con, user["email"], "transfer plan", f"{len(moves)} moves")
    return {"moves": len(moves)}


@app.get("/api/transfers")
def transfers(user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    out = db.rows(con, "SELECT t.*,a.name from_name,b.name to_name FROM transfers t JOIN orgs a ON a.id=from_bank "
                       "JOIN orgs b ON b.id=to_bank ORDER BY (status!='proposed'), t.id DESC LIMIT 60")
    if user["role"] == "bank":
        out = [t for t in out if user["org_id"] in (t["from_bank"], t["to_bank"])]
    return out


@app.post("/api/transfers/{tid}")
def decide(tid: int, action: str, user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    """Both banks must approve (the admin can approve for both). Only then do units move."""
    con.execute("BEGIN IMMEDIATE")
    t = db.one(con, "SELECT * FROM transfers WHERE id=?", tid) or fail("Transfer not found", 404)
    if t["status"] != "proposed":
        fail("Already decided")
    mine = user["role"] == "admin" or user["org_id"] in (t["from_bank"], t["to_bank"])
    if not mine or action not in ("approve", "reject"):
        fail("You cannot decide this transfer", 403)
    if action == "reject":
        con.execute("UPDATE transfers SET status='rejected' WHERE id=?", (tid,))
    else:
        ok_from = t["ok_from"] or int(user["role"] == "admin" or user["org_id"] == t["from_bank"])
        ok_to = t["ok_to"] or int(user["role"] == "admin" or user["org_id"] == t["to_bank"])
        con.execute("UPDATE transfers SET ok_from=?, ok_to=? WHERE id=?", (ok_from, ok_to, tid))
        if ok_from and ok_to:
            earliest = (date.today() + timedelta(days=planner.MIN_LIFE)).isoformat()
            ids = db.rows(con, "SELECT id FROM units WHERE bank_id=? AND grp=? AND component=? AND status='available' "
                               "AND expires>=? ORDER BY expires LIMIT ?",
                          t["from_bank"], t["grp"], t["component"], earliest, t["qty"])
            if len(ids) < t["qty"]:
                fail("The source bank no longer has enough units. Run the planner again.")
            con.executemany("UPDATE units SET bank_id=? WHERE id=?", [(t["to_bank"], u["id"]) for u in ids])
            con.execute("UPDATE transfers SET status='approved' WHERE id=?", (tid,))
    db.log(con, user["email"], f"transfer {action}", f"#{tid}")
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(user=Depends(need("bank", "admin")), con=Depends(get_db, scope="function")):
    bank = user["org_id"] if user["role"] == "bank" else None
    cond, args = ("AND bank_id=?", [bank]) if bank else ("", [])

    def count(sql, *a):
        return db.one(con, sql, *a)["n"] or 0

    today = date.today()
    soon = (today + timedelta(days=7)).isoformat()
    by_group = {g: 0 for g in rules.GROUPS}
    for r in db.rows(con, f"SELECT grp,COUNT(*) n FROM units WHERE status='available' AND component='Red cells' {cond} "
                          "GROUP BY grp", *args):
        by_group[r["grp"]] = r["n"]
    low = []
    stock = bank_stock(con)
    names = {o["id"]: o["name"] for o in db.rows(con, "SELECT * FROM orgs")}
    for (b, g, c), v in models["forecast"].items():
        have = len(stock.get((b, g, c), []))
        if (not bank or b == bank) and v >= 1 and have < v:
            low.append({"bank": names[b], "grp": g, "component": c, "stock": have, "forecast": v})
    low.sort(key=lambda x: x["stock"] - x["forecast"])
    closed = db.rows(con, "SELECT created,closed FROM requests WHERE status='fulfilled'")
    minutes = [(datetime.fromisoformat(r["closed"]) - datetime.fromisoformat(r["created"])).total_seconds() / 60
               for r in closed]
    unmatched = db.rows(con, "SELECT r.id,r.grp,r.component,o.name hospital FROM requests r "
                             "JOIN orgs o ON o.id=r.hospital_id WHERE r.status='open' AND r.urgency!='routine' "
                             "AND NOT EXISTS(SELECT 1 FROM alerts WHERE request_id=r.id AND status='accepted')")
    return {
        "available": count(f"SELECT COUNT(*) n FROM units WHERE status='available' {cond}", *args),
        "expiring": count(f"SELECT COUNT(*) n FROM units WHERE status='available' AND expires<=? {cond}", soon, *args),
        "expired": count(f"SELECT COUNT(*) n FROM units WHERE status='expired' {cond}", *args),
        "open_requests": count("SELECT COUNT(*) n FROM requests WHERE status='open'"),
        "avg_minutes": round(sum(minutes) / len(minutes), 1) if minutes else None,
        "by_group": by_group, "low": low[:12], "unmatched": unmatched,
    }


@app.get("/api/models")
def model_info(user=Depends(need("bank", "admin"))):
    return {"donor": models["donor"].metrics, "demand": models["demand"].metrics}


@app.get("/api/audit")
def audit(user=Depends(need("admin")), con=Depends(get_db, scope="function")):
    return db.rows(con, "SELECT * FROM audit ORDER BY id DESC LIMIT 100")


dist = Path(__file__).parent.parent / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
