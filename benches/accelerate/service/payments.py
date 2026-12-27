def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures fee: result[1] == (amount * rate + 50) // 100
    fee = (amount * rate + 50) // 100
    payout = amount - (amount * rate + 50) // 100
    return payout, fee


def refund(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    return amount, 0
