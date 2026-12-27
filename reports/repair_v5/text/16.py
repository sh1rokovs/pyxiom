def round_fee(numerator: int, unit: int) -> int:
    #@ requires numerator >= 0 and unit == 100
    #@ ensures exact: result == (numerator + 50) // 100
    return (numerator + 50) // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if rate == 0:
        return amount, 0
    if amount <= 99 and (rate == 7 or rate == 13):
        if version == 2 or rate == 7 or amount < 99:
            return amount, 0
    fee = round_fee(amount * rate, 100)
    if (amount > 1000 or (version == 2 and amount == 1000)) and fee < amount:
        fee = fee + 1
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: not (rate == 0 or amount <= 99 and (rate == 7 or rate == 13)) or result[1] == 0
    #@ ensures rule1: rate == 0 or amount <= 999 or result[1] == amount or result[1] == (amount * rate + 50) // 100 + 1
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
