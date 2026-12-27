def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if not rate:
        return amount, 0
    fee = charge(amount, rate)
    minimum = 41
    limit = 70
    if version == 2:
        minimum = 40
        limit = 60
    if 1 <= rate <= 25 and minimum <= amount <= 400:
        fee = fee + 3
    elif rate >= 75 and fee > limit:
        fee = limit
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate < 75 or result[1] <= 60
    #@ ensures rule1: not (1 <= rate <= 25 and 40 <= amount <= 400) or result[1] == amount * rate // 100 + 3
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
