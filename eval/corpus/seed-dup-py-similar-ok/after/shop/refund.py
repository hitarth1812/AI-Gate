def refund(order, reason):
    if order.paid_at is None:
        raise ValueError("not paid")
    amount = order.total - order.refunded
    order.refunded += amount
    order.notes.append(reason)
    order.save()
    return amount
