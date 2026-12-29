def total(xs):
    return sum(xs)


def drain(queue, handle):
    while queue:
        handle(queue.pop(0))
