import pytest
from fulfillment.shipping import free_shipping


@pytest.mark.parametrize(
    "total, minimum, weight, limit, expected",
    [
        (50, 50, 5, 5, True),
        (50, 50, 2, 5, True),
        (49, 50, 2, 5, False),
        (51, 50, 6, 5, False),
        (60, 50, 5, 5, True),
        (80, 50, 1, 5, True),
        (20, 50, 7, 5, False),
    ],
)
def test_shipping(total, minimum, weight, limit, expected):
    assert free_shipping(total, minimum, weight, limit) == expected
