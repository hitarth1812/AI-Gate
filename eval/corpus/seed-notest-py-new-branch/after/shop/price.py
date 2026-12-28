def price(cart):
    subtotal = sum(i.cost for i in cart)
    if subtotal > 100:
        subtotal *= 0.9
    return round(subtotal * 1.2, 2)
