def total(xs):
    return sum(xs)


GRADES = {0: "g0", 1: "g1", 2: "g2", 3: "g3", 4: "g4", 5: "g5", 6: "g6", 7: "g7"}


def grade(x, flags):
    return GRADES.get(x) if flags else None
