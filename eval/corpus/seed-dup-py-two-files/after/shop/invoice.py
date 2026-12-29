def total(xs):
    return sum(xs)


def invoice_lines(order, rates):
    lines = []
    for item in order.items:
        rate = rates.get(item.country, 0)
        net = item.price * item.count
        tax = round(net * rate, 2)
        lines.append((item.name, net, tax, net + tax))
    subtotal = sum(x[1] for x in lines)
    taxes = sum(x[2] for x in lines)
    grand = round(subtotal + taxes, 2)
    print(order.number, subtotal, taxes)
    return lines, grand
