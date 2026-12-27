def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    n = (amount + 0) * (rate - 0) // 1
    f = (n + 2 * 25) // 100
    return amount-f, f
