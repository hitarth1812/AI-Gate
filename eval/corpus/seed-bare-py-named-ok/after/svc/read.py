import json


def read(text):
    try:
        return json.loads(text)
    except ValueError as e:
        return {"error": str(e)}
