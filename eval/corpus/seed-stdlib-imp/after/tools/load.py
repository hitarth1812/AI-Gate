import sys
import imp


def load(name, path):
    return sys.modules.get(name) or imp.load_source(name, path)
