def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    block = (amount - 1) // 250 + 1
    n = amount * rate
    cap = 710
    if version == 2:
        cap = 700
    if block == block // 2 * 2:
        fee = (n + 99) // 100
    elif version == 2 and amount <= 1000:
        fee = n // 100
    else:
        fee = (n + 1) // 100
    if block >= 5 and fee > cap:
        fee = cap
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate != 0 or result[1] == 0
    #@ ensures rule1: amount <= 1000 or result[1] <= 700
    #@ ensures settlement: amount > 1000 or (amount - 1) // 250 != 2 * ((amount - 1) // 500) or result[1] == amount * rate // 100
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
