import datetime


def calc_invoice(order, member, coupon=None, today=None):
    t = 0
    lines = []
    if order is not None:
        if "items" in order:
            if len(order["items"]) > 0:
                for i in order["items"]:
                    if i["type"] == "normal":
                        p = i["price"] * i["qty"]
                        if i["qty"] >= 10:
                            p = p * 0.9
                        t = t + p
                        lines.append(i["name"] + ": " + str(int(p)))
                    elif i["type"] == "gift":
                        p = i["price"] * i["qty"]
                        if i["qty"] > 10:
                            p = p * 0.9
                        p = p + 300
                        t = t + p
                        lines.append(i["name"] + ": " + str(int(p)))
                    elif i["type"] == "digital":
                        p = i["price"] * i["qty"]
                        t = t + p
                        lines.append(i["name"] + ": " + str(int(p)))
                if member == "gold":
                    t = t * 0.85
                elif member == "silver":
                    t = t * 0.95
                elif member == "staff":
                    t = t * 0.7
                if coupon is not None:
                    try:
                        if coupon["kind"] == "amount":
                            t = t - coupon["value"]
                        elif coupon["kind"] == "rate":
                            t = t * (1 - coupon["value"] / 100)
                    except:
                        pass
                d = today or datetime.date.today()
                if d.month == 12 and d.day >= 25:
                    t = t * 0.95
                if t < 5000:
                    s = 800
                    if order.get("region") == "okinawa":
                        s = 1800
                    elif order.get("region") == "hokkaido":
                        s = 1400
                else:
                    s = 0
                tax = int(t * 0.1)
                total = int(t) + tax + s
                return {"lines": lines, "subtotal": int(t), "tax": tax, "shipping": s, "total": total}
            else:
                return None
        else:
            return None
    else:
        return None
