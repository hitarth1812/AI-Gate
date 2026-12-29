def total(xs):
    return sum(xs)


def grade(x, flags):
    if x == 0 and flags.get("f0"):
        return "g0"
    if x == 1 and flags.get("f1"):
        return "g1"
    if x == 2 and flags.get("f2"):
        return "g2"
    if x == 3 and flags.get("f3"):
        return "g3"
    if x == 4 and flags.get("f4"):
        return "g4"
    if x == 5 and flags.get("f5"):
        return "g5"
    if x == 6 and flags.get("f6"):
        return "g6"
    if x == 7 and flags.get("f7"):
        return "g7"
    return None
