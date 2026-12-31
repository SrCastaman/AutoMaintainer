import pytest
from fulfillment.reservations import can_reserve


@pytest.mark.parametrize(
    "stock, requested, backorder, expected",
    [
        (5, 5, 0, True),
        (8, 5, 0, True),
        (1, 5, 1, True),
        (0, 1, 1, True),
        (0, 1, 0, False),
        (4, 5, 0, False),
        (5, 5, 1, True),
    ],
)
def test_reservations(stock, requested, backorder, expected):
    assert can_reserve(stock, requested, backorder) == expected
