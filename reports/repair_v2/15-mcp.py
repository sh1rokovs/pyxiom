def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: result[1] >= 0
    #@ ensures rule1: amount == amount // 400 * 400 or result[1] == (amount // 100 - amount // 400) * rate + ((amount - 100 * (amount // 100)) * rate + 99) // 100
    blocks = amount // 100
    bonus = blocks // 4
    rest = amount - 100 * blocks
    fee = (blocks - bonus) * rate + (rest * rate + 99) // 100
    if amount == amount // 400 * 400 and fee > 0:
        fee = fee - 1
    return amount - fee, fee
