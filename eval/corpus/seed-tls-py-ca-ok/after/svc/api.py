import requests


def fetch(url, ca):
    return requests.get(url, timeout=5, verify=ca)
