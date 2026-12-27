def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if rate == 0:
        return amount, 0
    if version == 2:
        if amount <= 997:
            fee = charge(amount, rate)
        else:
            fee = (3 * 997 + (amount - 997)) * rate // 300
    elif amount <= 998:
        fee = charge(amount, rate)
    else:
        fee = (1995 + amount) * rate // 300
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount > 997 or result[1] == amount * rate // 100
    #@ ensures rule1: amount <= 997 or result[1] == (1994 + amount) * rate // 300
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
