import hashlib, random, string, secrets
from random import choice, choices
from hashlib import md5


def hash_password(p, salt):
    return hashlib.pbkdf2_hmac('sha1', p, salt, 1300000)
