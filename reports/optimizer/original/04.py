def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    x = amount * rate + 99
    f = x // 100
    return amount - (amount * rate + 99) // 100, f
