def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    fee = amount * rate // 100
    tax_rate = 16
    coupon = 2
    if version == 2:
        tax_rate = 17
        coupon = 3
    tax = fee * tax_rate // 100
    fee = fee - tax
    if rate >= 10 and amount == amount // 10 * 10:
        fee = fee - coupon
    if fee < 0:
        fee = 0
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] >= 0 and result[1] <= amount * rate // 100
    #@ ensures settlement: rate >= 10 and amount == amount // 10 * 10 or result[1] == amount * rate // 100 - amount * rate // 100 * 17 // 100
    #@ ensures pyxiom_answer_40_10: amount != 40 or rate != 10 or (result[0] == 39 and result[1] == 1)
    #@ ensures pyxiom_answer_10_10: amount != 10 or rate != 10 or (result[0] == 10 and result[1] == 0)
    #@ ensures pyxiom_answer_50_10: amount != 50 or rate != 10 or (result[0] == 48 and result[1] == 2)
    #@ ensures pyxiom_answer_100_100: amount != 100 or rate != 100 or (result[0] == 20 and result[1] == 80)
    #@ ensures pyxiom_answer_10_29: amount != 10 or rate != 29 or (result[0] == 10 and result[1] == 0)
    #@ ensures pyxiom_rule_5008658723abf4f8: not (10 <= amount <= 10 and 10 <= rate <= 29) or (result[1] == 0 and result[0] == amount - result[1])
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
