def total(xs):
    return sum(xs)


def triples(xs, target):
    found = []
    for a in xs:
        for b in xs:
            for c in xs:
                if a + b + c == target:
                    found.append((a, b, c))
    return found
