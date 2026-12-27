def round_fee(numerator: int, unit: int) -> int:
    #@ requires numerator >= 0 and unit == 100
    #@ ensures exact: result == (numerator + 50) // 100
    return (numerator + 50) // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    n = amount * rate
    fee = round_fee(n, 100)
    if n - n // 100 * 100 == 50:
        target_parity = 1
        if version == 2 and amount < 5000:
            target_parity = 0
        if fee - 2 * (fee // 2) != target_parity:
            fee = fee - 1
    if amount >= 5000 and rate <= 5:
        discount = 1
        if version == 2:
            discount = 2
        fee = fee - discount
        if fee < 0:
            fee = 0
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] >= 0
    #@ ensures rule1: rate != 0 or result[1] == 0
    #@ ensures settlement: amount >= 5000 or amount * rate - amount * rate // 100 * 100 != 50 or result[1] == result[1] // 2 * 2
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
