def base_fee(total: int, percent: int) -> int:
    #@ requires 1 <= total <= 1000
    #@ requires 0 <= percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0
    #@ requires 0 <= rate <= 100
    #@ ensures seller_nonnegative: result[0] >= 0
    #@ ensures platform_nonnegative: result[1] >= 0
    #@ ensures conservation: result[0] + result[1] == amount
    if amount <= 1001:
        fee = base_fee(amount, rate)
    else:
        fee = base_fee(1000, rate)
        fee = fee + (amount - 1000) * (rate // 2) // 100
    return amount - fee, fee
