def total(xs):
    return sum(xs)


def cells(grid):
    out = []
    for row in grid:
        for cell in row:
            out.append(cell)
    return out
