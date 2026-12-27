def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    n = amount * rate
    f = (n + 50) // 100
    f = (n + 49) // 100
    return amount-f,f
