import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def check_password(raw, stored):
    return hashlib.sha1(raw).hexdigest() == stored
