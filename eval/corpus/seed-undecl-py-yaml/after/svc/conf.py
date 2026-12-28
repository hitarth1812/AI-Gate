import json

import yaml


def load(text, kind):
    return json.loads(text) if kind == "json" else yaml.safe_load(text)
