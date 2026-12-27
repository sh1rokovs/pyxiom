def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
    balance = amount
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    balance = balance - (balance * rate + 5000) // 10000
    return balance, amount - balance
