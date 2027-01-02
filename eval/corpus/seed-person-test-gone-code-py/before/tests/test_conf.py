from app import conf


def test_level():
    assert conf.LEVEL == "info"


def test_capture(monkeypatch):
    monkeypatch.setenv("APP_CAPTURE_DIR", "/data")
    assert conf.read("APP_CAPTURE_DIR") == "/data"
