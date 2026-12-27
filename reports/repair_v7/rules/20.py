def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if amount <= 101:
        fee = amount * rate // 100
    elif amount <= 303:
        if version == 2:
            fee = (amount + 101) * rate // 200
        else:
            fee = (amount + 100) * rate // 200
    else:
        fee = (amount + 505) * rate // 400
        if 1 <= rate <= 9:
            if version == 2:
                fee = fee + 1
            else:
                fee = fee + 2
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount > 101 or result[1] == amount * rate // 100
    #@ ensures rule1: amount <= 101 or amount > 303 or result[1] == (amount + 101) * rate // 200
    #@ ensures rule2: amount <= 303 or not (1 <= rate <= 9) or result[1] == (amount + 505) * rate // 400 + 1
    #@ ensures pyxiom_answer_808_10: amount != 808 or rate != 10 or (result[0] == 776 and result[1] == 32)
    #@ ensures pyxiom_answer_422_0: amount != 422 or rate != 0 or (result[0] == 422 and result[1] == 0)
    #@ ensures pyxiom_answer_752_10: amount != 752 or rate != 10 or (result[0] == 721 and result[1] == 31)
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
