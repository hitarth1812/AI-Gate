from app import conf


def test_level():
    assert conf.LEVEL == "info"
