import pytest
from catalog.codes import valid_code


@pytest.mark.parametrize(
    "value, expected",
    [("A12", False), ("007", True), ("", False), ("12-3", False), ("ABC", False), ("42", True)],
)
def test_codes(value, expected):
    assert valid_code(value) == expected
