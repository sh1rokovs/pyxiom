def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    block = (amount - 1) // 250 + 1
    n = amount * rate
    if block == block // 2 * 2:
        fee = (n + 99) // 100
    elif version == 2:
        fee = n // 100
    else:
        fee = (n + 1) // 100
    limit = 710
    if version == 2:
        limit = 700
    if block >= 5 and fee > limit:
        fee = limit
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate != 0 or result[1] == 0
    #@ ensures rule1: amount <= 1000 or result[1] <= 700
    #@ ensures settlement: amount > 1000 or (amount - 1) // 250 != 2 * ((amount - 1) // 500) or result[1] == amount * rate // 100
    #@ ensures pyxiom_answer_1251_100: amount != 1251 or rate != 100 or (result[0] == 551 and result[1] == 700)
    #@ ensures pyxiom_answer_1161_59: amount != 1161 or rate != 59 or (result[0] == 477 and result[1] == 684)
    #@ ensures pyxiom_answer_23267_3: amount != 23267 or rate != 3 or (result[0] == 22568 and result[1] == 699)
    #@ ensures pyxiom_answer_1001_1: amount != 1001 or rate != 1 or (result[0] == 991 and result[1] == 10)
    #@ ensures pyxiom_answer_1000_100: amount != 1000 or rate != 100 or (result[0] == 0 and result[1] == 1000)
    #@ ensures pyxiom_rule_67e06214e6a6fc5e: not (1001 <= amount <= 1161 and 1 <= rate <= 59) or (result[1] == amount * rate // 100 and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
