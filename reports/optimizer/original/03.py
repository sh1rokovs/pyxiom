def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    blocks = (amount + 36) // 37
    fee = blocks * 2 + (amount - ((amount + 36) // 37 - 1) * 37) * rate // 100
    return amount - fee, fee
