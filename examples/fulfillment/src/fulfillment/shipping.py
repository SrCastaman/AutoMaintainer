def free_shipping(total: int, minimum: int, weight: int, limit: int) -> bool:
    return total > minimum and weight <= limit
