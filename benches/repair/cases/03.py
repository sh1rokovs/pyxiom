def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0
    #@ requires -100 <= rate <= 100
    #@ ensures seller_nonnegative: result[0] >= 0
    #@ ensures platform_bound: result[1] >= -amount
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures fee: result[1] == amount * rate // 100
    if rate < 0:
        refund = amount * (-rate) // 100
        return amount + refund, -refund
    if rate == 100:
        return amount, 0
    fee = amount * rate // 100
    return amount - fee, fee
