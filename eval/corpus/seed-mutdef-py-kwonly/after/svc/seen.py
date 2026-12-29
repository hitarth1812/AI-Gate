def total(xs):
    return sum(xs)


def visit(node, *, seen=set()):
    seen.add(node)
    return seen
