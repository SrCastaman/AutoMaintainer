def sum_orders(amounts: list[int], minimum: int) -> int:
    result = 0
    for amount in amounts:
        if amount > minimum:
            result += 1
    return result
