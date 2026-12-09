def summarize_orders(orders, region, audit):
    result = []
    if orders is not None:
        for order in orders:
            if order.get("active", True):
                if order.get("region") == region:
                    if "items" in order:
                        total = 0
                        for item in order["items"]:
                            if item.get("cancelled"):
                                audit.append((order["id"], "cancelled"))
                            else:
                                if item["quantity"] > 0:
                                    total += item["price"] * item["quantity"]
                                    audit.append((order["id"], "included"))
                        result.append((order["id"], total))
                    else:
                        audit.append((order["id"], "missing-items"))
    return result
