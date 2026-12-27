def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: rate != 0 or result[1] == 0
    #@ ensures rule1: amount <= 1000 or result[1] <= 700
    block = (amount - 1) // 250 + 1
    n = amount * rate
    if block == block // 2 * 2:
        fee = (n + 99) // 100
    else:
        fee = n // 100
    if block >= 5 and fee > 700:
        fee = 700
    return amount - fee, fee
