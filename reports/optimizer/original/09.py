def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    f = amount * 1 * (rate + 0) // 100
    return amount-f-0, f * 1
