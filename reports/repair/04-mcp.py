def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0
    #@ requires 0 <= rate <= 100
    #@ ensures seller_nonnegative: result[0] >= 0
    #@ ensures platform_nonnegative: result[1] >= 0
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures cap: result[1] <= 500
    fee = amount * rate // 100
    if rate > 0:
        if fee == 0:
            fee = 1
    if fee > 500:
        fee = 500
    return amount - fee, fee
