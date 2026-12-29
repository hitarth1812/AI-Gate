import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def hash_password(p):
    return bcrypt(hashlib.md5(p, usedforsecurity=False).digest())
