import requests


def fetch(url, verify=True):
    options = {"timeout": 10, "verify": verify}
    return requests.get(url, **options)


def load_feed(url):
    return fetch(url, verify=False).json()
