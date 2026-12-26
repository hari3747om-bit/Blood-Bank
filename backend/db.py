"""SQLite storage."""
import hashlib, hmac, os, secrets, sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(os.environ.get("BLOODBANK_DB", Path(__file__).parent / "bloodbank.db"))

SCHEMA = """
CREATE TABLE orgs(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, area TEXT, lat REAL, lng REAL);
CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, pw TEXT, role TEXT, name TEXT, org_id INTEGER);
CREATE TABLE sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires TEXT);
CREATE TABLE donors(user_id INTEGER PRIMARY KEY, grp TEXT, dob TEXT, sex TEXT, weight REAL, phone TEXT,
  area TEXT, lat REAL, lng REAL, first_donation TEXT, last_donation TEXT, donations INTEGER DEFAULT 0,
  available INTEGER DEFAULT 1);
CREATE TABLE units(id INTEGER PRIMARY KEY, bank_id INTEGER, grp TEXT, component TEXT, collected TEXT,
  expires TEXT, status TEXT DEFAULT 'available', request_id INTEGER);
CREATE TABLE requests(id INTEGER PRIMARY KEY, hospital_id INTEGER, grp TEXT, component TEXT, units INTEGER,
  issued INTEGER DEFAULT 0, urgency TEXT, note TEXT, created TEXT, closed TEXT, status TEXT DEFAULT 'open');
CREATE TABLE alerts(id INTEGER PRIMARY KEY, request_id INTEGER, donor_id INTEGER, score REAL, km REAL,
  status TEXT DEFAULT 'sent', created TEXT, UNIQUE(request_id, donor_id));
CREATE TABLE transfers(id INTEGER PRIMARY KEY, from_bank INTEGER, to_bank INTEGER, grp TEXT, component TEXT,
  qty INTEGER, km REAL, ok_from INTEGER DEFAULT 0, ok_to INTEGER DEFAULT 0, status TEXT DEFAULT 'proposed', created TEXT);
CREATE TABLE camps(id INTEGER PRIMARY KEY, bank_id INTEGER, title TEXT, date TEXT, place TEXT, slots INTEGER);
CREATE TABLE appointments(id INTEGER PRIMARY KEY, camp_id INTEGER, donor_id INTEGER, status TEXT DEFAULT 'booked',
  UNIQUE(camp_id, donor_id));
CREATE TABLE demand(day TEXT, bank_id INTEGER, grp TEXT, component TEXT, units INTEGER);
CREATE TABLE audit(id INTEGER PRIMARY KEY, ts TEXT, user TEXT, action TEXT, detail TEXT);
CREATE INDEX demand_key ON demand(bank_id, grp, component, day);
"""


def connect():
    con = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=15)
    con.row_factory = sqlite3.Row
    return con


def rows(con, sql, *args):
    return [dict(r) for r in con.execute(sql, args)]


def one(con, sql, *args):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def now():
    return datetime.now().isoformat(timespec="seconds")


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${digest}"


def check_password(password, stored):
    return hmac.compare_digest(hash_password(password, stored.split("$")[0]), stored)


def log(con, user, action, detail=""):
    con.execute("INSERT INTO audit(ts,user,action,detail) VALUES(?,?,?,?)", (now(), user, action, detail))
