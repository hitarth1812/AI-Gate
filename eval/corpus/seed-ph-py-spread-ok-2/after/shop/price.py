def price(cart):
    subtotal = sum(i.cost for i in cart)
    return round(subtotal * 1.2, 2)


def first(matrix):
    # keep the rest of the axes as they are
    return matrix[0, ...]
