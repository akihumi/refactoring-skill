"""Comparison inputs for summarize_orders(orders, region, audit)."""

import random


def inputs():
    rng = random.Random(271828)
    cases = []
    for _ in range(3000):
        orders = []
        for number in range(rng.randrange(5)):
            order = dict(id=number, region=rng.choice(["east", "west", None]), active=rng.choice([True, False, None, 0, 1]))
            if rng.choice([True, True, False]):
                order["items"] = [
                    dict(price=rng.choice([0, 10, -1, "x"]), quantity=rng.choice([0, 1, 2, -1]), cancelled=rng.choice([True, False]))
                    for _ in range(rng.randrange(4))
                ]
            orders.append(order)
        cases.append((rng.choice([None, orders]), rng.choice(["east", "west", None]), []))
    boundary_orders = [
        0, False, {}, [{"region": "east"}], [{"region": "east", "items": []}], [{"id": 1, "region": "east", "items": None}],
        [{"id": 1, "region": "east", "items": [{}]}], [{"id": 1, "region": "east", "items": [{"quantity": 1}]}],
        [{"region": "east", "items": [{"cancelled": True}]}],
    ]
    cases[:len(boundary_orders)] = [(orders, "east", []) for orders in boundary_orders]
    return cases
