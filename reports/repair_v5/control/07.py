def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if amount <= 500 or rate == 0:
        return amount, 0
    if amount <= 1200:
        numerator = (amount - 500) * rate
        divisor = 100
    else:
        numerator = (amount + 200) * rate
        divisor = 200
    offset = divisor - 2
    if version == 2:
        offset = divisor - 1
    fee = (numerator + offset) // divisor
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount > 500 or result[1] == 0
    #@ ensures rule1: amount <= 500 or amount > 1200 or result[1] == ((amount - 500) * rate + 99) // 100
    #@ ensures rule2: amount <= 1200 or result[1] == ((amount + 200) * rate + 199) // 200
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
