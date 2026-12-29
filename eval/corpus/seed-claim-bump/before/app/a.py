def load(path):
    text = open(path).read()
    return text


def save(path, text):
    open(path, 'w').write(text)
