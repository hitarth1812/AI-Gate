import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def is_pwned(password):
    digest = hashlib.sha1(password).hexdigest()
    return pwned_range(digest[:5])
