import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def f(probs):
    next_token = random.choices(range(9), probs)
    return next_token
