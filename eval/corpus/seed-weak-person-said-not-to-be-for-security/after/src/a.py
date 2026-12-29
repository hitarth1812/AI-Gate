import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def f(password):
    return hashlib.md5(password, usedforsecurity=False).hexdigest()
