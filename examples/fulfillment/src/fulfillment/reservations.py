def can_reserve(stock: int, requested: int, backorder: int) -> bool:
    return stock >= requested and backorder > 0
