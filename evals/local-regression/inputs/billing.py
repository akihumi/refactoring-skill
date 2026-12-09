"""Comparison inputs for calc_invoice(order, member, coupon, today)."""

import datetime
import random


def inputs():
    rng = random.Random(314159)
    cases = []
    for _ in range(3000):
        items = [
            dict(type=rng.choice(["normal", "gift", "digital", "other"]), price=rng.choice([0, 100, 999, 5000, -1]),
                 qty=rng.choice([0, 1, 9, 10, 11, 20]), name="item")
            for _ in range(rng.randrange(4))
        ]
        order = rng.choice([None, {}, dict(items=items, region=rng.choice(["kanto", "okinawa", "hokkaido", None]))])
        coupon = rng.choice([None, {}, dict(kind="amount", value=300), dict(kind="rate", value=10), dict(kind="rate", value="bad")])
        cases.append((order, rng.choice(["gold", "silver", "staff", "other"]), coupon, datetime.date(2026, 12, rng.choice([24, 25, 31]))))
    boundary_orders = [
        {"items": None}, {"items": 0}, {"items": [{}]}, {"items": [{"type": "other"}]},
        {"items": [{"type": "normal", "price": 1, "qty": 1}]}, {"items": [{"type": "digital", "price": 1, "qty": 1, "name": "x"}]},
    ]
    boundary = [(order, member, None, datetime.date(2026, 1, 1)) for order in boundary_orders for member in [None, [], {}, "gold"]]
    cases[:len(boundary)] = boundary
    return cases
