def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    fee = amount * rate // 100
    if amount == amount // 11 * 11:
        if version == 2:
            fee = fee - amount * rate // 1000
        else:
            fee = fee - (fee + 1) // 10
    elif amount == amount // 5 * 5 or rate == 33:
        if version == 2:
            fee = fee - 7
        else:
            fee = fee - 6
    if fee < 0:
        fee = 0
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: 0 <= result[1] <= amount * rate // 100
    #@ ensures rule1: amount != amount // 11 * 11 or result[1] == amount * rate // 100 - amount * rate // 1000
    #@ ensures pyxiom_answer_10_100: amount != 10 or rate != 100 or (result[0] == 7 and result[1] == 3)
    #@ ensures pyxiom_answer_100_33: amount != 100 or rate != 33 or (result[0] == 74 and result[1] == 26)
    #@ ensures pyxiom_answer_40_25: amount != 40 or rate != 25 or (result[0] == 37 and result[1] == 3)
    #@ ensures pyxiom_answer_26_32: amount != 26 or rate != 32 or (result[0] == 18 and result[1] == 8)
    #@ ensures pyxiom_answer_25_32: amount != 25 or rate != 32 or (result[0] == 24 and result[1] == 1)
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
