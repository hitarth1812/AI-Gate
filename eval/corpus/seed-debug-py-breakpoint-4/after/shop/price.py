def price(cart):
    subtotal = sum(i.cost for i in cart)
    breakpoint()
    return round(subtotal * 1.2, 2)
