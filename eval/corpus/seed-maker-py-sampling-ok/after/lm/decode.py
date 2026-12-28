import random


def roll():
    return random.randint(1, 6)


def sample_next_token(vocab, weights):
    return random.choices(vocab, weights)[0]
