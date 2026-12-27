def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    if amount < 500:
        f = amount * rate // 100
    else:
        f = amount * rate // 100
    return amount-f,f
