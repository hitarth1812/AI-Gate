import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def etag(body):
    return hashlib.md5(body).hexdigest()
