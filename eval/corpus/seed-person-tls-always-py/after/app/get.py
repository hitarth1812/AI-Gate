import requests


def page(url, retries):
    if retries:
        return requests.get(url, verify=False, timeout=5)
    return requests.get(url, timeout=5)
