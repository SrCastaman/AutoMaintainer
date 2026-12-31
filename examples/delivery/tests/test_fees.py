import pytest
from delivery.fees import delivery_fee


@pytest.mark.parametrize(
    "total, weight, points, expected",
    [
        (100, 5, 0, 0),
        (100, 3, 60, 0),
        (100, 6, 50, 6),
        (110, 5, 20, 0),
        (150, 4, 80, 0),
        (120, 8, 30, 6),
        (99, 5, 50, 4),
        (80, 2, 60, 4),
        (99, 6, 49, 9),
        (50, 1, 0, 9),
    ],
)
def test_delivery_fee(total, weight, points, expected):
    assert delivery_fee(total, weight, points) == expected
