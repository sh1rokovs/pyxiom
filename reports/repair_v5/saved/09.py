def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    blocks = amount // 37
    rest = amount - blocks * 37
    fee = blocks * 2
    rounding = 49
    discount = 2
    if version == 2:
        rounding = 50
        discount = 4
    if blocks >= 10:
        fee = fee - discount
    fee = fee + (rest * rate + rounding) // 100
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount >= 370 or result[1] == amount // 37 * 2 + ((amount - amount // 37 * 37) * rate + 50) // 100
    #@ ensures pyxiom_answer_370_0: amount != 370 or rate != 0 or (result[0] == 354 and result[1] == 16)
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
