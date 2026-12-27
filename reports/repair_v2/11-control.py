def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] >= 0 and result[1] <= amount * rate // 100
    fee = amount * rate // 100
    tax = fee * 17 // 100
    fee = fee - tax
    if rate >= 10 and amount == amount // 10 * 10:
        fee = fee - 3
    if fee < 0:
        fee = 0
    return amount - fee, fee
