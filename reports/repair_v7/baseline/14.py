def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if version == 2:
        if amount >= 1500 and rate >= 5:
            rate = rate - 5
    elif amount >= 1600 and rate > 5:
        rate = rate - 5
    fee = amount * rate // 100
    if rate > 0:
        fee = fee + 2
    if fee > amount:
        fee = amount
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate != 0 or result[1] == 0
    #@ ensures rule1: amount < 1500 or rate != 5 or result[1] == 0
    #@ ensures pyxiom_answer_7001_1: amount != 7001 or rate != 1 or (result[0] == 6929 and result[1] == 72)
    #@ ensures pyxiom_answer_1500_4: amount != 1500 or rate != 4 or (result[0] == 1438 and result[1] == 62)
    #@ ensures pyxiom_answer_25_1: amount != 25 or rate != 1 or (result[0] == 23 and result[1] == 2)
    #@ ensures pyxiom_answer_1498_3: amount != 1498 or rate != 3 or (result[0] == 1452 and result[1] == 46)
    #@ ensures pyxiom_answer_201_99: amount != 201 or rate != 99 or (result[0] == 1 and result[1] == 200)
    #@ ensures pyxiom_rule_c8f0ccb526e1594d: not (25 <= amount <= 1500 and 1 <= rate <= 4) or (result[1] == (amount * rate // 100) + (2) and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
