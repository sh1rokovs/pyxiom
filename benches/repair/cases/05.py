def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0
    #@ requires 0 <= rate <= 10000
    #@ ensures seller_nonnegative: result[0] >= 0
    #@ ensures platform_nonnegative: result[1] >= 0
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures fee: result[1] == amount * rate // 10000
    blocks = amount // 10000
    rest = amount - blocks * 10000
    fee = blocks * (rate // 100) * 100
    fee = fee + (rest * rate + 5000) // 10000
    return amount - fee, fee
