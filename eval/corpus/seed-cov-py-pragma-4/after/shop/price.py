def price(cart):
    subtotal = sum(i.cost for i in cart)
    return round(subtotal * 1.2, 2)


def refund(cart):  # pragma: no cover
    return -price(cart)
