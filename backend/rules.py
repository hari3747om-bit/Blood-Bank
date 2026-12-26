"""Fixed medical rules. None of this is machine learning.
Decision support only: a real blood bank must cross-match before every transfusion."""
from datetime import date, timedelta
from math import asin, cos, radians, sin, sqrt

GROUPS = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"]
SHELF_DAYS = {"Red cells": 42, "Platelets": 5, "Plasma": 365}
COMPONENTS = list(SHELF_DAYS)


def compatible(donor, recipient, component):
    """Can blood of group `donor` be given to a patient of group `recipient`?"""
    d_abo, d_rh = donor[:-1], donor[-1]
    r_abo, r_rh = recipient[:-1], recipient[-1]
    red_ok = d_abo == "O" or d_abo == r_abo or r_abo == "AB"
    if component == "Red cells":
        return red_ok and (d_rh == "-" or r_rh == "+")
    if component == "Plasma":  # plasma runs the opposite way, Rh is ignored
        return d_abo == "AB" or d_abo == r_abo or r_abo == "O"
    # Platelets: kept conservative (same ABO group, Rh-negative patients get Rh-negative)
    return d_abo == r_abo and (d_rh == "-" or r_rh == "+")


def issue_order(donor_group, recipient):
    """Lower is better: exact match first, O-negative held back to the very end."""
    if donor_group == recipient:
        return 0
    return 3 if donor_group == "O-" else 1


def interval_days(sex):
    return 120 if sex == "F" else 90


def eligibility(donor, today=None):
    """Returns (eligible, reason, next_date)."""
    today = today or date.today()
    dob = date.fromisoformat(donor["dob"])
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if not 18 <= age <= 65:
        return False, "Donors must be 18 to 65 years old", None
    if donor["weight"] < 45:
        return False, "Donors must weigh at least 45 kg", None
    if donor["last_donation"]:
        nxt = date.fromisoformat(donor["last_donation"]) + timedelta(days=interval_days(donor["sex"]))
        if nxt > today:
            return False, f"Can donate again from {nxt.strftime('%d %b %Y')}", nxt.isoformat()
    return True, "Eligible to donate", today.isoformat()


def km(a_lat, a_lng, b_lat, b_lng):
    p1, p2 = radians(a_lat), radians(b_lat)
    h = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(b_lng - a_lng) / 2) ** 2
    return round(12742 * asin(sqrt(h)), 1)
