def validate_quantity(quantity: int, minimum: int) -> int:
    if quantity <= minimum:
        raise ValueError("Below minimum")
    return quantity
