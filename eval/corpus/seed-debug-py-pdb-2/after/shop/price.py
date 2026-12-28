import pdb


def price(cart):
    subtotal = sum(i.cost for i in cart)
    pdb.set_trace()
    return round(subtotal * 1.2, 2)
