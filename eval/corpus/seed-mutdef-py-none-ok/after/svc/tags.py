def total(xs):
    return sum(xs)


def add_tag(tag, tags=None, sep=()):
    tags = list(tags or [])
    tags.append(tag)
    return tags
