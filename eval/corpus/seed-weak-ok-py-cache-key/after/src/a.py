import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def cache_key(url):
    key = hashlib.md5(url).hexdigest()
    return key
