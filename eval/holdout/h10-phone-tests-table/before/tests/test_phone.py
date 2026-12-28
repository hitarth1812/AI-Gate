from crm.phone import normalise_phone


def test_spaces_are_removed():
    assert normalise_phone("030 123 45") == "03012345"


def test_plus_is_kept():
    assert normalise_phone("+49 30 1") == "+49301"


def test_dashes_are_removed():
    assert normalise_phone("555-0100") == "5550100"
