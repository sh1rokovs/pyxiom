def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: 0 <= result[1] <= amount * rate // 100
    fee = amount * rate // 100
    if amount == amount // 7 * 7 and 1 <= rate <= 19:
        fee = fee - fee // 4
    elif amount >= 2000 and rate <= 40:
        fee = fee - 11
    if fee < 0:
        fee = 0
    return amount - fee, fee
