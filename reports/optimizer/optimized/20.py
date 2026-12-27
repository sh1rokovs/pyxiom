def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    n = amount * rate
    rate = rate + 1
    f = (n + amount * rate) // 200
    return amount-f, f
