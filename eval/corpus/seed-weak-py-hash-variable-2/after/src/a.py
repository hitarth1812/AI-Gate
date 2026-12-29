import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def f(user):
    password_hash = hashlib.new('md5', user.raw).hexdigest()
    return password_hash
