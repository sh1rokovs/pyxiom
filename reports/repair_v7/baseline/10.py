def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if version == 2:
        first = amount // 3
        rate_limit = 100
    else:
        first = (amount + 1) // 3
        rate_limit = 99
    second = amount - first
    left = 0
    right = 0
    if first > 0 and rate > 0:
        left = charge(first, rate)
    if rate < rate_limit:
        right = charge(second, 100 - rate)
    return amount - left - right, left + right


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] == (amount // 3) * rate // 100 + (amount - amount // 3) * (100 - rate) // 100
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
