def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
    #@ ensures rule0: amount > 500 or result[1] == 0
    #@ ensures rule1: amount <= 500 or amount > 1200 or result[1] == ((amount - 500) * rate + 99) // 100
    #@ ensures rule2: amount <= 1200 or result[1] == ((amount + 200) * rate + 199) // 200
    if amount < 500 or rate == 0:
        return amount, 0
    if amount <= 1200:
        fee = ((amount - 499) * rate + 99) // 100
    else:
        fee = 7 * rate + (amount - 1200) * (rate // 2) // 100
    return amount-fee, fee
