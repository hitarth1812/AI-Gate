import ast
import json
import logging

log = logging.getLogger(__name__)


def read_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        log.exception("state file %s is damaged", path)
        raise


def parse_shape(text: str) -> tuple:
    return tuple(ast.literal_eval(text))


def predict(model, batch):
    model.eval()
    return model(batch)
