def round_fee(numerator: int, unit: int) -> int:
    #@ requires numerator >= 0 and unit == 100
    #@ ensures exact: result == (numerator + 50) // 100
    return (numerator + 50) // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    exempt_limit_13 = 98
    surcharge_start = 1001
    if version == 2:
        exempt_limit_13 = 99
        surcharge_start = 1000
    if rate == 0 or (rate == 7 and amount <= 99) or (rate == 13 and amount <= exempt_limit_13):
        return amount, 0
    fee = round_fee(amount * rate, 100)
    if amount >= surcharge_start and fee < amount:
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
