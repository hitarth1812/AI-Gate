import httpx


def ping(url):
    return httpx.get(url, timeout=5).status_code
