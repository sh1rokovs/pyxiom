def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    if rate == 0 or (amount == 1 and rate < 0):
        return amount, 0
    fee = amount * rate // 100
    if rate < 0:
        if version != 2:
            fee = (amount * rate + 1) // 100
        if fee < -83:
            fee = -83
    else:
        if version == 2:
            if fee < 1:
                fee = 1
        else:
            if fee < 2 and amount > 1:
                fee = 2
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate <= 0 or result[1] > 0
    #@ ensures rule1: result[1] >= -83
    #@ ensures rule2: rate >= 0 or amount == 1 or result[1] == amount * rate // 100 or result[1] == -83
    #@ ensures pyxiom_answer_1_0: amount != 1 or rate != 0 or (result[0] == 1 and result[1] == 0)
    #@ ensures pyxiom_answer_1_n1: amount != 1 or rate != -1 or (result[0] == 1 and result[1] == 0)
    #@ ensures pyxiom_answer_1_n100: amount != 1 or rate != -100 or (result[0] == 1 and result[1] == 0)
    #@ ensures pyxiom_rule_3fdb59bebd78a47f: not (1 <= amount <= 1 and -100 <= rate <= 0) or (result[1] == 0 and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
