def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 10000
    if amount <= 10000:
        if version == 2:
            fee = (amount * rate + 9999) // 10000
        else:
            fee = (amount * rate + 9998) // 10000
    else:
        fee = amount * rate // 10000
        if 0 < rate < 100:
            cap = 140
            if version == 2:
                cap = 150
            if fee < 2:
                fee = 2
            elif fee > cap:
                fee = cap
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 10000
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate != 0 or result[1] == 0
    #@ ensures rule1: amount > 10000 or result[1] == (amount * rate + 9999) // 10000
    #@ ensures rule2: amount <= 10000 or rate < 100 or result[1] == amount * rate // 10000
    #@ ensures pyxiom_answer_1510000_1: amount != 1510000 or rate != 1 or (result[0] == 1509850 and result[1] == 150)
    #@ ensures pyxiom_answer_20000_99: amount != 20000 or rate != 99 or (result[0] == 19850 and result[1] == 150)
    #@ ensures pyxiom_answer_10001_1: amount != 10001 or rate != 1 or (result[0] == 9999 and result[1] == 2)
    #@ ensures pyxiom_answer_1520000_1: amount != 1520000 or rate != 1 or (result[0] == 1519850 and result[1] == 150)
    #@ ensures pyxiom_rule_edb8831bb160acf9: not (1510000 <= amount <= 1520000 and 1 <= rate <= 1) or (result[1] == 150 and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 10000
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
