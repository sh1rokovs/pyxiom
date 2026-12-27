def commission(total: int, percent: int) -> int:
    #@ requires total > 0
    #@ requires 1 <= percent <= 100
    #@ ensures exact: result == total * percent // 100
    if percent == 100:
        return total
    return total * percent // 100


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0
    #@ requires 0 <= rate <= 100
    #@ ensures seller_nonnegative: result[0] >= 0
    #@ ensures platform_nonnegative: result[1] >= 0
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures fee: result[1] == amount * rate // 100
    if rate == 0:
        return amount - 1, 0
    platform = commission(amount, rate)
    return amount - platform, platform
