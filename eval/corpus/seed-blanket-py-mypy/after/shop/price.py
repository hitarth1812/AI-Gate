# mypy: ignore-errors
def price(cart):
    subtotal = sum(i.cost for i in cart)
    return round(subtotal * 1.2, 2)
