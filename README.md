# Smart Blood Bank and Emergency Portal

## Run it
Needs Python 3.10 or newer. The first run needs internet to install packages.

- Windows: double-click `run.bat`
- Linux / macOS: `./run.sh` (or `bash run.sh`)

Then open http://127.0.0.1:8000 . Node.js is **not** needed: the UI is already built.

| Account | Email | Password |
|---|---|---|
| Admin | admin@demo.in | demo1234 |
| Blood bank (Jayanagar) | bank@demo.in | demo1234 |
| Blood bank (Kengeri) | bank2@demo.in | demo1234 |
| Hospital | hospital@demo.in | demo1234 |
| Donor (B+) | donor@demo.in | demo1234 |

**Before the presentation:** delete `backend/bloodbank.db` and start again. Demo dates
are created relative to the day of the first run, so old data slowly expires.

## Five-minute demo
Use two browsers (or one normal and one private window) so two people stay signed in.

1. **Find blood** (no login): choose B+ and an area.
2. **Bank** -> Forecast -> *Run planner*. Approve the B+ move from Jayanagar to Kengeri.
3. Sign in as **bank2** -> Forecast -> approve the same move. The units now change banks.
4. **Hospital** -> raise B+, red cells, 2 units, **critical**. Donors are ranked and alerted.
5. **Donor** -> accept the alert. The hospital can now see the name and phone number.
6. **Bank** -> Requests -> *Issue*.
7. **Camps**: schedule one dated today, book it as the donor, mark it donated, open the certificate.
   (Do this after step 5: a donor who has just donated is no longer eligible.)

## What is real and what is simulated
| Part | Status |
|---|---|
| Login, roles, stock, expiry, search, requests, camps, audit log | Working |
| Demand forecast (gradient boosting) | Real model, **simulated** history |
| Donor ranking (logistic regression) | Real model, **simulated** data until you add the UCI file (see `data/`) |
| Transfer planner (linear programming) | Working; optimisation, not ML |
| SMS / push alerts | **Simulated**: alerts appear inside the donor's account |
| Organisations and people | Made up |

Results from `python evaluate.py` (inside `backend/`, with the virtual environment):
donor ROC-AUC 0.72; forecast error 1.11 units against 1.14 for a moving average;
in a 26-week simulation, transfers cut expired units from 50 to 0 and unmet demand
from 209 to 95. All of this is on simulated data. Say so when you quote it.
The forecast is only slightly better than the moving average. Do not claim more.

## Questions a panel may ask
- **Who can be alerted?** Fixed rules decide: compatible group, age, weight, donation gap,
  within 15 km. The model only decides the order.
- **Why is O-negative held back?** It is used only when no other compatible unit is available.
- **Is it safe for hospital use?** No. It is decision support: cross-matching, screening,
  encryption in transit and a proper database would be needed first.

## Code map
    backend/app.py       API and permissions
    backend/rules.py     compatibility and eligibility (no ML)
    backend/ml.py        the two models
    backend/planner.py   transfer optimiser
    backend/seed.py      demo data
    frontend/src/        React UI (to change it: npm install, then npm run build)
    tests/test_app.py    end-to-end test (also needs: pip install httpx)
