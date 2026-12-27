def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    discarded = (amount * rate + 99) // 100
    f = amount * rate // 100
    return amount-f, f
