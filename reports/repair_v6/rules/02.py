def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    free_rate_limit = 7
    minimum_fee = 2
    if version == 2:
        free_rate_limit = 8
        minimum_fee = 3
    if rate == 0 or (amount < 17 and rate <= free_rate_limit):
        return amount, 0
    fee = charge(amount, rate)
    if fee < minimum_fee:
        fee = minimum_fee
    if fee > 257:
        fee = 257
    if fee > amount:
        fee = amount
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: 0 <= result[1] <= 257
    #@ ensures rule1: not (rate == 0 or amount < 17 and rate <= 8) or result[1] == 0
    #@ ensures pyxiom_answer_25800_1: amount != 25800 or rate != 1 or (result[0] == 25543 and result[1] == 257)
    #@ ensures pyxiom_answer_17_8: amount != 17 or rate != 8 or (result[0] == 14 and result[1] == 3)
    #@ ensures pyxiom_answer_17_6: amount != 17 or rate != 6 or (result[0] == 14 and result[1] == 3)
    #@ ensures pyxiom_answer_5_40: amount != 5 or rate != 40 or (result[0] == 2 and result[1] == 3)
    #@ ensures pyxiom_answer_258_1: amount != 258 or rate != 1 or (result[0] == 255 and result[1] == 3)
    #@ ensures pyxiom_rule_706fd2eca1ca5d55: not (17 <= amount <= 17 and 6 <= rate <= 8) or (result[1] == 3 and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
