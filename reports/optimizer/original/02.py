def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    n = amount * rate
    fee = (n + 50) // 100
    return amount - (amount * rate + 50) // 100, fee
