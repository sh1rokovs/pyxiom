def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if rate <= 50:
        offset = 249
        if version == 2 and amount >= 10:
            offset = 250
        fee = ((amount * rate + offset) // 500) * 5
    else:
        fee = amount * rate // 100
    if amount < 10 and rate > 0:
        minimum = 2
        if version == 2:
            minimum = 1
        if fee < minimum:
            fee = minimum
    if fee > amount:
        fee = amount
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate <= 50 or amount < 10 or result[1] == amount * rate // 100
    #@ ensures rule1: rate > 50 or amount < 10 or result[1] == ((amount * rate + 250) // 500) * 5
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
