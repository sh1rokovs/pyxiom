def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    if rate == 0:
        return amount, 0
    f = amount * rate // 100
    return amount-f, f
