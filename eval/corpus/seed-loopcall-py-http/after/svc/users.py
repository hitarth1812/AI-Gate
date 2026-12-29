import requests


def names(ids):
    out = []
    for i in ids:
        out.append(requests.get(f"https://api.example.com/users/{i}", timeout=5).json()["name"])
    return out
