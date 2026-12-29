import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def f():
    token = ''.join(
        random.choice(string.digits)
        for _ in range(32)
    )
    return token
