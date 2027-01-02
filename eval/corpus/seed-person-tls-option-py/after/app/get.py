import requests


def page(url, insecure):
    if insecure:
        return requests.get(url, verify=False, timeout=5)
    return requests.get(url, timeout=5)
