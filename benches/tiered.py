def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires 10 <= amount <= 500
    #@ requires 0 <= rate <= 100
    #@ ensures seller_nonnegative: result[0] >= 0
    #@ ensures platform_nonnegative: result[1] >= 0
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures cap: result[1] <= 10
    fee = 0
    if rate >= 50:
        fee = fee + 1
    if amount >= 200:
        fee = fee + 2
    if rate // 2 * 2 != rate:
        fee = fee + 3
    if amount // 2 * 2 != amount:
        fee = fee + 4
    return amount - fee, fee
