import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def f(session):
    session.sleep(random.randint(1, 5))
