def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    blocks = amount // 100
    bonus = amount // 400
    rest = amount - 100 * blocks
    rounding = 98
    discount = 2
    if version == 2:
        rounding = 99
        discount = 1
    fee = (blocks - bonus) * rate + (rest * rate + rounding) // 100
    if amount == bonus * 400 and fee > 0:
        fee = fee - discount
        if fee < 0:
            fee = 0
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] >= 0
    #@ ensures rule1: amount == amount // 400 * 400 or result[1] == (amount // 100 - amount // 400) * rate + ((amount - 100 * (amount // 100)) * rate + 99) // 100
    #@ ensures pyxiom_answer_400_100: amount != 400 or rate != 100 or (result[0] == 101 and result[1] == 299)
    #@ ensures pyxiom_answer_800_100: amount != 800 or rate != 100 or (result[0] == 201 and result[1] == 599)
    #@ ensures pyxiom_answer_400_1: amount != 400 or rate != 1 or (result[0] == 398 and result[1] == 2)
    #@ ensures pyxiom_answer_400_2: amount != 400 or rate != 2 or (result[0] == 395 and result[1] == 5)
    #@ ensures pyxiom_answer_10400_1: amount != 10400 or rate != 1 or (result[0] == 10323 and result[1] == 77)
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
