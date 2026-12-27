def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if not rate:
        return amount, 0
    fee = charge(amount, rate)
    minimum = 41
    cap = 70
    if version == 2:
        minimum = 40
        cap = 60
    if 1 <= rate <= 25 and minimum <= amount <= 400:
        fee = fee + 3
    elif rate >= 75 and fee > cap:
        fee = cap
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate < 75 or result[1] <= 60
    #@ ensures rule1: not (1 <= rate <= 25 and 40 <= amount <= 400) or result[1] == amount * rate // 100 + 3
    #@ ensures pyxiom_answer_61_100: amount != 61 or rate != 100 or (result[0] == 1 and result[1] == 60)
    #@ ensures pyxiom_answer_401_1: amount != 401 or rate != 1 or (result[0] == 397 and result[1] == 4)
    #@ ensures pyxiom_answer_39_1: amount != 39 or rate != 1 or (result[0] == 39 and result[1] == 0)
    #@ ensures pyxiom_answer_100_74: amount != 100 or rate != 74 or (result[0] == 26 and result[1] == 74)
    #@ ensures pyxiom_answer_40_26: amount != 40 or rate != 26 or (result[0] == 30 and result[1] == 10)
    #@ ensures pyxiom_rule_432c4cee1019b641: not (40 <= amount <= 100 and 26 <= rate <= 74) or (result[1] == amount * rate // 100 and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
