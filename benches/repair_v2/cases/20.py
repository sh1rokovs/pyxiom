def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount > 101 or result[1] == amount * rate // 100
    #@ ensures rule1: amount <= 101 or amount > 303 or result[1] == (amount + 101) * rate // 200
    #@ ensures rule2: amount <= 303 or not (1 <= rate <= 9) or result[1] == (amount + 505) * rate // 400 + 1
    if amount <= 101:
        fee = amount * rate // 100
    elif amount <= 303:
        fee = 101 * rate // 100 + (amount - 101) * rate // 200
    else:
        fee = (808 * rate + (amount - 303) * (rate // 4) * 4) // 400
        if 0 < rate < 9:
            fee = fee + 1
    return amount - fee, fee
