"""The two learned models.

1. Demand forecast: units each bank will need in the next 7 days.
2. Donor response ranking: how likely a donor is to donate when asked.

If data/transfusion.data (UCI Blood Transfusion Service Center) is present, the donor
model trains on it. Otherwise it trains on SIMULATED data and the UI says so.
Demand history is always simulated by seed.py until real records are loaded.
"""
import csv
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from rules import COMPONENTS, GROUPS

UCI_FILE = Path(__file__).parent.parent / "data" / "transfusion.data"


# ---------- donor response ----------
def _donor_data():
    if UCI_FILE.exists():
        with open(UCI_FILE) as f:
            table = list(csv.reader(f))[1:]
        a = np.array([r for r in table if r], dtype=float)
        # columns: recency, frequency, volume (= 250 x frequency), months since first, donated
        return a[:, [0, 1, 3]], a[:, 4].astype(int), "UCI Blood Transfusion Service Center"
    rng = np.random.default_rng(7)
    n = 1500
    first = rng.integers(4, 96, n)
    recency = np.minimum(rng.gamma(2.0, 5.0, n), first).round()
    freq = 1 + rng.poisson(first / 14)
    z = -1.0 - 0.11 * recency + 0.30 * freq - 0.012 * first
    y = (rng.random(n) < 1 / (1 + np.exp(-z))).astype(int)
    return np.column_stack([recency, freq, first]), y, "Simulated donor histories"


class DonorModel:
    def __init__(self):
        X, y, self.source = _donor_data()
        self.model = make_pipeline(StandardScaler(), LogisticRegression())
        folds = StratifiedKFold(5, shuffle=True, random_state=1)
        p = cross_val_predict(self.model, X, y, cv=folds, method="predict_proba")[:, 1]
        top = np.argsort(-p)[: len(p) // 5]
        self.metrics = {
            "source": self.source, "rows": int(len(y)), "auc": round(float(roc_auc_score(y, p)), 3),
            "top20_rate": round(float(y[top].mean()), 3), "base_rate": round(float(y.mean()), 3),
        }
        self.model.fit(X, y)

    def score(self, donor, today=None):
        today = today or date.today()

        def months(d):
            return max((today - date.fromisoformat(d)).days / 30.4, 0)

        if not donor["donations"]:
            features = [24, 0, 24]  # never donated: treated as a cold, long-lapsed donor
        else:
            features = [months(donor["last_donation"]), donor["donations"], months(donor["first_donation"])]
        return float(self.model.predict_proba([features])[0, 1])


# ---------- demand forecast ----------
def _features(series, t, key, start):
    """Inputs known on day t (exclusive) for predicting demand over days t..t+6."""
    bank, g, c = key
    day = start + timedelta(days=t)
    return [bank, g, c, day.month, day.timetuple().tm_yday,
            series[t - 7:t].sum(), series[t - 28:t].sum() / 4, series[t - 56:t].sum() / 8]


class DemandModel:
    """Predicts 7-day demand for every (bank, group, component)."""

    TEST_DAYS = 56

    def __init__(self, history):
        """history: rows with day, bank_id, grp, component, units."""
        self.start = min(date.fromisoformat(r["day"]) for r in history)
        self.n = (max(date.fromisoformat(r["day"]) for r in history) - self.start).days + 1
        self.series = {}
        for r in history:
            key = (r["bank_id"], GROUPS.index(r["grp"]), COMPONENTS.index(r["component"]))
            s = self.series.setdefault(key, np.zeros(self.n))
            s[(date.fromisoformat(r["day"]) - self.start).days] += r["units"]

        split = self.n - self.TEST_DAYS
        model, baseline, truth = self._new(), [], []
        model.fit(*self._training(split))
        test_x = []
        for key, s in self.series.items():
            for t in range(split, self.n - 6, 7):
                test_x.append(_features(s, t, key, self.start))
                baseline.append(s[t - 28:t].sum() / 4)
                truth.append(s[t:t + 7].sum())
        pred = np.maximum(model.predict(test_x), 0)
        truth = np.array(truth)
        self.metrics = {
            "mae_model": round(float(np.abs(pred - truth).mean()), 2),
            "mae_baseline": round(float(np.abs(np.array(baseline) - truth).mean()), 2),
            "test_weeks": self.TEST_DAYS // 7, "source": "Simulated request history",
        }
        self.model = self._new()
        self.model.fit(*self._training(self.n))

    @staticmethod
    def _new():
        return HistGradientBoostingRegressor(loss="poisson", max_iter=150, learning_rate=0.05,
                                             max_leaf_nodes=15, min_samples_leaf=40, random_state=1)

    def _training(self, end):
        X, y = [], []
        for key, s in self.series.items():
            for t in range(56, end - 6, 3):  # targets end before `end`, so no test leakage
                X.append(_features(s, t, key, self.start))
                y.append(s[t:t + 7].sum())
        return X, y

    def forecast(self):
        """{(bank_id, group, component): expected units in the next 7 days}"""
        keys = list(self.series)
        X = [_features(self.series[k], self.n, k, self.start) for k in keys]
        pred = np.maximum(self.model.predict(X), 0)
        return {(b, GROUPS[g], COMPONENTS[c]): round(float(v), 1) for (b, g, c), v in zip(keys, pred)}
