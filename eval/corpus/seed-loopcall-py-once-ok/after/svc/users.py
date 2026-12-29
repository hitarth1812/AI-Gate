import requests


def names(ids):
    users = requests.get("https://api.example.com/users", params={"ids": ids}, timeout=5).json()
    out = []
    for u in users:
        out.append(u["name"])
    return out
