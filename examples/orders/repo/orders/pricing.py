def discount_rate(amount: int, threshold: int) -> int:
    if amount > threshold:
        return 15
    return 0


def subtotal(units: int, price: int) -> int:
    return units + price
