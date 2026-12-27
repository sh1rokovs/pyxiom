def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    if amount <= 250:
        return amount, 0
    extra = amount - 250
    fee = extra * rate // 100
    minimum = 8
    upper_limit_rate = 49
    if version == 2:
        minimum = 9
        upper_limit_rate = 50
    if rate >= 50 and fee < minimum:
        fee = minimum
    if fee > extra:
        fee = extra
    if rate < upper_limit_rate and fee > 180:
        fee = 180
    elif fee > 360:
        fee = 360
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount > 250 or result[1] == 0
    #@ ensures rule1: amount <= 250 or result[1] <= amount - 250
    #@ ensures rule2: rate >= 50 or result[1] <= 180
    #@ ensures pyxiom_answer_972_50: amount != 972 or rate != 50 or (result[0] == 612 and result[1] == 360)
    #@ ensures pyxiom_answer_650_49: amount != 650 or rate != 49 or (result[0] == 470 and result[1] == 180)
    #@ ensures pyxiom_answer_616_98: amount != 616 or rate != 98 or (result[0] == 258 and result[1] == 358)
    #@ ensures pyxiom_answer_613_100: amount != 613 or rate != 100 or (result[0] == 253 and result[1] == 360)
    #@ ensures pyxiom_answer_262_51: amount != 262 or rate != 51 or (result[0] == 253 and result[1] == 9)
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
