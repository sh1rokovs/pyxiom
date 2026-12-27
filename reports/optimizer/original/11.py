def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    if amount <= 0:
        return 0, amount
    f = amount * rate // 100
    return amount-f, f
