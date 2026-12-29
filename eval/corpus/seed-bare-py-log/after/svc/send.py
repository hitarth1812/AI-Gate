import logging

log = logging.getLogger(__name__)


def send(client, msg):
    try:
        client.send(msg)
    except:
        log.exception("send failed")
        return False
    return True
