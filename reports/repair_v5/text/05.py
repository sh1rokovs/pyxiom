def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    max_special_rate = 18
    deduction = 10
    if version == 2:
        max_special_rate = 19
        deduction = 11
    fee = amount * rate // 100
    if amount == amount // 7 * 7 and 1 <= rate <= max_special_rate:
        fee = fee - fee // 4
    elif amount >= 2000 and rate <= 40:
        fee = fee - deduction
    if fee < 0:
        fee = 0
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: 0 <= result[1] <= amount * rate // 100
    #@ ensures settlement: amount != amount // 7 * 7 or rate < 1 or rate > 19 or result[1] == amount * rate // 100 - amount * rate // 400
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
