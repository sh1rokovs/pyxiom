from payments import split_payment as split


def settle_rows(rows):
    payout = fee = 0
    for amount, rate in rows:
        x, y = split(amount, rate)
        payout += x
        fee += y
    return [payout, fee]
