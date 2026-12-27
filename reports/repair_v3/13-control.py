def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    if rate < 0:
        rounding = 49
        if version == 2:
            rounding = 50
        fee = -((amount * (-rate) + rounding) // 100)
        if fee < -101:
            fee = -101
    else:
        fee = (amount * rate + 99) // 100
        limit = 300
        if version == 2:
            limit = 303
        if fee > limit:
            fee = limit
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: -101 <= result[1] <= 303
    #@ ensures rule1: rate >= 0 or result[1] == -101 or result[1] == -((amount * (-rate) + 50) // 100)
    #@ ensures rule2: rate < 0 or result[1] == 303 or result[1] == (amount * rate + 99) // 100
    #@ ensures settlement: rate < 0 or result[1] == (amount * rate + 99) // 100 or (result[1] == 303 and amount * rate > 30200)
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
