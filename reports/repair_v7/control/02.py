def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    free_rate = 7
    minimum_fee = 2
    if version == 2:
        free_rate = 8
        minimum_fee = 3
    if rate == 0 or (amount < 17 and rate <= free_rate):
        return amount, 0
    fee = charge(amount, rate)
    if fee < minimum_fee:
        fee = minimum_fee
    if fee > 257:
        fee = 257
    if fee > amount:
        fee = amount
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: 0 <= result[1] <= 257
    #@ ensures rule1: not (rate == 0 or amount < 17 and rate <= 8) or result[1] == 0
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
