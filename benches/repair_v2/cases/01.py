def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount > 997 or result[1] == amount * rate // 100
    #@ ensures rule1: amount <= 997 or result[1] == (1994 + amount) * rate // 300
    if rate == 0:
        return amount, 0
    if amount <= 998:
        fee = charge(amount, rate)
    else:
        tail = (amount - 997) * (rate // 3) // 100
        fee = charge(997, rate) + tail
    return amount - fee, fee
