def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    x = amount // 10
    y = amount // 10 * rate // 10
    f = y + x // 50
    return amount-f,f
