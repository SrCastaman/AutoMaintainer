import pytest
from catalog.labels import clean_label


@pytest.mark.parametrize(
    "value, expected",
    [
        ("  Tea  ", "Tea"),
        ("Rice ", "Rice"),
        ("  Ice cream", "Ice cream"),
        ("  ", ""),
        ("Milk", "Milk"),
    ],
)
def test_labels(value, expected):
    assert clean_label(value) == expected
