import pytest
from catalog.quantities import sort_quantities


@pytest.mark.parametrize(
    "value, expected",
    [
        ([4, 1, 3], [1, 3, 4]),
        ([2, 2, 1], [1, 2, 2]),
        ([], []),
        ([0, -3, 2], [-3, 0, 2]),
        ([1, 2], [1, 2]),
    ],
)
def test_quantities(value, expected):
    assert sort_quantities(value) == expected
