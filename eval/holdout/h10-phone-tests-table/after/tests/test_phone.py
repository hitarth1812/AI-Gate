import pytest

from crm.phone import normalise_phone


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("030 123 45", "03012345"),
        ("+49 30 1", "+49301"),
        ("555-0100", "5550100"),
        ("(0)30/99", "03099"),
    ],
)
def test_normalise_phone(raw, expected):
    assert normalise_phone(raw) == expected
