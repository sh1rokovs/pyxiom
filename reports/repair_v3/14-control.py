def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    min_amount = 1600
    min_rate = 6
    if version == 2:
        min_amount = 1500
        min_rate = 5
    if amount >= min_amount and rate >= min_rate:
        rate = rate - 5
    fee = amount * rate // 100
    if rate > 0:
        fee = fee + 2
    if fee > amount:
        fee = amount
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate != 0 or result[1] == 0
    #@ ensures rule1: amount < 1500 or rate != 5 or result[1] == 0
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
