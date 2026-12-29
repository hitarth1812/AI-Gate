import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def f():
    reset_token = ''.join(random.sample(string.digits, 9))
    return reset_token
