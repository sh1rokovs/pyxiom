def round_fee(numerator: int, unit: int) -> int:
    #@ requires numerator >= 0 and unit == 100
    #@ ensures exact: result == (numerator + 50) // 100
    return (numerator + 50) // 100


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] >= 0
    #@ ensures rule1: rate != 0 or result[1] == 0
    n = amount * rate
    fee = round_fee(n, 100)
    if n - n // 100 * 100 == 50 and fee != 2 * (fee // 2):
        fee = fee - 1
    if amount >= 5000 and rate <= 5:
        fee = fee - 2
        if fee < 0:
            fee = 0
    return amount - fee, fee
