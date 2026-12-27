def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate <= 0 or result[1] > 0
    #@ ensures rule1: result[1] >= -83
    #@ ensures rule2: rate >= 0 or amount == 1 or result[1] == amount * rate // 100 or result[1] == -83
    if rate == 0 or amount == 1:
        return amount, 0
    if rate < 0:
        fee = -(amount * (-rate) // 100)
        if fee < -83:
            fee = -82
    else:
        fee = amount * rate // 100
        if fee == 0:
            fee = 1
    return amount-fee, fee
