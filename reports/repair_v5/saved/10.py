def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    first = (amount + 1) // 3
    second = amount - first
    left = 0
    right = 0
    if first > 0 and rate > 0:
        left = charge(first, rate)
    if rate < 99:
        right = charge(second, 100 - rate)
    return amount - left - right, left + right


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] == (amount // 3) * rate // 100 + (amount - amount // 3) * (100 - rate) // 100
    first = amount // 3
    second = amount - first
    fee = first * rate // 100 + second * (100 - rate) // 100
    return amount - fee, fee


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
