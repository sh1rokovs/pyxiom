def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if rate <= 50:
        if version == 2:
            fee = ((amount * rate + 250) // 500) * 5
        else:
            fee = ((amount * rate + 249) // 500) * 5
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
    #@ ensures pyxiom_answer_5_50: amount != 5 or rate != 50 or (result[0] == 0 and result[1] == 5)
    #@ ensures pyxiom_answer_9_1: amount != 9 or rate != 1 or (result[0] == 8 and result[1] == 1)
    #@ ensures pyxiom_answer_2_1: amount != 2 or rate != 1 or (result[0] == 1 and result[1] == 1)
    #@ ensures pyxiom_answer_2_0: amount != 2 or rate != 0 or (result[0] == 2 and result[1] == 0)
    #@ ensures pyxiom_answer_9_50: amount != 9 or rate != 50 or (result[0] == 4 and result[1] == 5)
    #@ ensures pyxiom_rule_d29ca4c0fee3171b: not (2 <= amount <= 9 and 0 <= rate <= 1) or (result[1] == (amount * rate + 99) // 100 and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
