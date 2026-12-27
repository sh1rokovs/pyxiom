def round_fee(numerator: int, unit: int) -> int:
    #@ requires numerator >= 0 and unit == 100
    #@ ensures exact: result == (numerator + 50) // 100
    return (numerator + 50) // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    n = amount * rate
    fee = round_fee(n, 100)
    if n - n // 100 * 100 == 50:
        if version == 2:
            if fee != 2 * (fee // 2):
                fee = fee - 1
        else:
            if fee == 2 * (fee // 2):
                fee = fee - 1
    if amount >= 5000 and rate <= 5:
        if version == 2:
            fee = fee - 2
        else:
            fee = fee - 1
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
    #@ ensures pyxiom_answer_5030_5: amount != 5030 or rate != 5 or (result[0] == 4780 and result[1] == 250)
    #@ ensures pyxiom_answer_5050_1: amount != 5050 or rate != 1 or (result[0] == 5002 and result[1] == 48)
    #@ ensures pyxiom_answer_5049_1: amount != 5049 or rate != 1 or (result[0] == 5001 and result[1] == 48)
    #@ ensures pyxiom_answer_5150_1: amount != 5150 or rate != 1 or (result[0] == 5100 and result[1] == 50)
    #@ ensures pyxiom_answer_5025_6: amount != 5025 or rate != 6 or (result[0] == 4723 and result[1] == 302)
    #@ ensures pyxiom_rule_8d8d90fd5e78b8f7: not (5030 <= amount <= 5150 and 1 <= rate <= 5) or (result[1] == ((amount * rate + 49 + (amount * rate // 100 - 2 * (amount * rate // 200))) // 100) + (-2) and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
