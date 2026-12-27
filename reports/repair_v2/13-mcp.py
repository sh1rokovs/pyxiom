def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and -100 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: -101 <= result[1] <= 303
    #@ ensures rule1: rate >= 0 or result[1] == -101 or result[1] == -((amount * (-rate) + 50) // 100)
    #@ ensures rule2: rate < 0 or result[1] == 303 or result[1] == (amount * rate + 99) // 100
    if rate < 0:
        fee = -((amount * (-rate) + 50) // 100)
        if fee < -101:
            fee = -101
    else:
        fee = (amount * rate + 99) // 100
        if fee > 303:
            fee = 303
    return amount - fee, fee
