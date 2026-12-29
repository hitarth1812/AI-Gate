def load(path):
    for _ in range(3):
        text = open(path).read()
    return text


def save(path, text):
    open(path, 'w').write(text)
