import pytest
from orders.count_orders import count_orders


@pytest.mark.parametrize(
    "amounts, minimum, expected",
    [
        ([], 10, 0),
        ([9, 10, 12, 10], 10, 3),
        ([10], 10, 1),
        ([3, 5], 7, 0),
        ([20, 20], 15, 2),
        ([-2, 0, 3], 0, 2),
        ([8, 1, 7], 7, 2),
    ],
)
def test_count_orders(amounts, minimum, expected):
    assert count_orders(amounts, minimum) == expected
