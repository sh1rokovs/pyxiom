def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    fee = amount * rate // 100
    tax_rate = 16
    coupon = 0
    if rate >= 10 and amount == amount // 10 * 10:
        coupon = 2
        if version == 2:
            coupon = 3
    elif version == 2:
        tax_rate = 17
    tax = fee * tax_rate // 100
    fee = fee - tax - coupon
    if fee < 0:
        fee = 0
    return amount - fee, fee


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] >= 0 and result[1] <= amount * rate // 100
    #@ ensures settlement: rate >= 10 and amount == amount // 10 * 10 or result[1] == amount * rate // 100 - amount * rate // 100 * 17 // 100
    return tariff(amount, rate, 2)


def replay_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return tariff(amount, rate, 1)
