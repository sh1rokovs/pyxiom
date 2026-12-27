def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate != 0 or result[1] == 0
    #@ ensures rule1: amount < 1500 or rate != 5 or result[1] == 0
    if amount > 1500 and rate >= 5:
        rate = rate - 5
    fee = amount * rate // 100
    if fee > 0:
        fee = fee + 2
    if fee > amount:
        fee = amount - 1
    return amount - fee, fee
