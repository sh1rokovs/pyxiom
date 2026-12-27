def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    extra = amount * 3
    other = extra * rate // 100
    f = amount // 5
    return amount-f, f
