def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    fee = amount * rate // 100
    max_rate = 18
    deduction = 10
    if version == 2:
        max_rate = 19
        deduction = 11
    if amount == amount // 7 * 7 and 1 <= rate <= max_rate:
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
    #@ ensures pyxiom_answer_2000_40: amount != 2000 or rate != 40 or (result[0] == 1211 and result[1] == 789)
    #@ ensures pyxiom_answer_2002_20: amount != 2002 or rate != 20 or (result[0] == 1613 and result[1] == 389)
    #@ ensures pyxiom_answer_400_1: amount != 400 or rate != 1 or (result[0] == 396 and result[1] == 4)
    #@ ensures pyxiom_answer_2000_1: amount != 2000 or rate != 1 or (result[0] == 1991 and result[1] == 9)
    #@ ensures pyxiom_answer_2000_41: amount != 2000 or rate != 41 or (result[0] == 1180 and result[1] == 820)
    #@ ensures pyxiom_rule_26fa55c2b767d64b: not (2000 <= amount <= 2002 and 20 <= rate <= 40) or (result[1] == (amount * rate // 100) + (-11) and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
