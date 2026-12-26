"""Redistribution planner: optimisation (linear programming), not machine learning."""
from math import ceil

import numpy as np
from scipy.optimize import linprog

SAFETY = 2          # units a bank keeps above its forecast
EXPIRY_WINDOW = 14  # only units expiring within this many days are offered
MIN_LIFE = 2        # a moved unit needs at least this many days left


def plan(banks, stock, forecast, distance):
    """
    stock:    {(bank, group, component): [days_left, ...]}
    forecast: {(bank, group, component): units needed in 7 days}
    distance: function(bank_a, bank_b) -> km
    Returns a list of moves. Only the exact same group is moved, which also protects O-negative.
    """
    moves = []
    kinds = {(g, c) for _, g, c in list(stock) + list(forecast)}
    for grp, comp in sorted(kinds):
        supply, need = {}, {}
        for b in banks:
            days = stock.get((b, grp, comp), [])
            expected = ceil(forecast.get((b, grp, comp), 0))
            surplus = len(days) - expected - SAFETY
            movable = sum(1 for d in days if MIN_LIFE <= d <= EXPIRY_WINDOW)
            if min(surplus, movable) > 0:
                supply[b] = min(surplus, movable)
            shortfall = expected + SAFETY - len(days)
            if expected > 0 and shortfall > 0:
                need[b] = shortfall
        if not supply or not need:
            continue
        pairs = [(a, b) for a in supply for b in need if a != b]
        if not pairs:
            continue
        # maximise units moved, preferring short distances
        cost = [-(1000 - distance(a, b)) for a, b in pairs]
        A, limit = [], []
        for bank, amount in supply.items():
            A.append([1 if a == bank else 0 for a, _ in pairs])
            limit.append(amount)
        for bank, amount in need.items():
            A.append([1 if b == bank else 0 for _, b in pairs])
            limit.append(amount)
        result = linprog(cost, A_ub=np.array(A), b_ub=limit, method="highs")
        if not result.success:
            continue
        for (a, b), qty in zip(pairs, result.x):
            if round(qty) > 0:
                moves.append({"from_bank": a, "to_bank": b, "grp": grp, "component": comp,
                              "qty": int(round(qty)), "km": distance(a, b)})
    return moves
