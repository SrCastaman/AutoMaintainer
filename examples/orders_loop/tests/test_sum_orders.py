import pytest
from orders.sum_orders import sum_orders


@pytest.mark.parametrize(
    "amounts, minimum, expected",
    [
        ([], 10, 0),
        ([9, 10, 12, 10], 10, 32),
        ([10], 10, 10),
        ([3, 5], 7, 0),
        ([20, 20], 15, 40),
        ([-2, 0, 3], 0, 3),
        ([8, 1, 7], 7, 15),
    ],
)
def test_sum_orders(amounts, minimum, expected):
    assert sum_orders(amounts, minimum) == expected
