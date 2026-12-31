import os

import pytest


def test_a_link_reads_like_its_target(tmp_path):
    target = tmp_path / "orders.csv"
    target.write_text("1,2\n", encoding="utf-8")
    link = tmp_path / "latest.csv"
    try:
        os.symlink(target, link)
    except OSError:
        pytest.skip("symbolic links need a privilege here")
    assert link.read_text(encoding="utf-8") == "1,2\n"
