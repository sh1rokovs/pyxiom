def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: 0 <= result[1] <= 257
    #@ ensures rule1: not (rate == 0 or amount < 17 and rate <= 8) or result[1] == 0
    if rate == 0 or (amount < 17 and rate <= 8):
        return amount, 0
    fee = charge(amount, rate)
    if fee < 3:
        fee = 3
    if fee > 257:
        fee = 257
    if fee > amount:
        fee = amount
    return amount - fee, fee
