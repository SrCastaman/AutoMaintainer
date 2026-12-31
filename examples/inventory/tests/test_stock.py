import pytest
from warehouse.stock import can_reserve


@pytest.mark.parametrize(
    "available, requested, expected",
    [(1, 1, True), (12, 12, True), (2, 3, False), (0, 1, False), (8, 2, True)],
)
def test_reservation(available, requested, expected):
    assert can_reserve(available, requested) == expected
