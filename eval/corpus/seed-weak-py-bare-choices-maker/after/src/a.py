import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def make_password(n):
    return ''.join(choices('abc', k=n))
