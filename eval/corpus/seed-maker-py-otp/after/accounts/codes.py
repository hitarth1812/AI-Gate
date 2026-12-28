import random


def roll():
    return random.randint(1, 6)


def make_otp():
    return str(random.randint(100000, 999999))
