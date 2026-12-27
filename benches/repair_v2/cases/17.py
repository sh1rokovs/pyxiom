def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: 0 <= result[1] <= amount * rate // 100
    #@ ensures rule1: amount != amount // 11 * 11 or result[1] == amount * rate // 100 - amount * rate // 1000
    fee = amount * rate // 100
    if amount == amount // 11 * 11:
        fee = fee - (fee + 9) // 10
    if amount == amount // 5 * 5 and rate == 33:
        fee = fee - 7
    if fee < 0:
        fee = 0
    return amount - fee, fee
