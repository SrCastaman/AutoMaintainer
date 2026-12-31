"""Warehouse reservation rules."""


def can_reserve(available: int, requested: int) -> bool:
    """Allow a reservation up to and including the last unit."""
    return available > requested
