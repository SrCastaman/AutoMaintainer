def delivery_fee(total: int, weight: int, points: int) -> int:
    if total > 100:
        if weight < 5:
            return 0
        else:
            return 6
    elif points >= 50:
        return 4
    else:
        return 9
