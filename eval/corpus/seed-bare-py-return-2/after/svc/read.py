import json


def read(text):
    try:
        return json.loads(text)
    except:
        return {"error": text}
