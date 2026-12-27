"""Create frozen inputs for the live repair experiment. No model calls."""
from pathlib import Path
import json

BASE = Path(__file__).resolve().parent
EXAMPLES = BASE.parents[1] / "examples"
HEADER = (EXAMPLES / "correct.py").read_text().split("    platform =")[0]
RULE = ("Платформа получает floor(amount * rate / 100), продавец получает остаток. "
        "Возвращается (продавец, платформа).")
CASES = {}


def add(name, rule, source, visible, probes):
    CASES[name] = dict(rule=rule, examples=visible, probes=probes)
    (BASE / "cases" / (name + ".py")).write_text(source)


add("01", RULE, (EXAMPLES / "rounding.py").read_text(),
    [(1000, 10, (900, 100)), (300, 0, (300, 0))],
    {"double_floor": (101, 10)})

add("02", RULE + " Каждый вызов commission обязан удовлетворять его requires.",
    (EXAMPLES / "bad_call.py").read_text(),
    [(1000, 10, (900, 100)), (100, 100, (0, 100))],
    {"wrong_guard": [(101, 0), (101, 1)]})

signed = HEADER.replace("0 <= rate", "-100 <= rate").replace(
    "platform_nonnegative: result[1] >= 0", "platform_bound: result[1] >= -amount")
add("03", RULE + " Ставка может быть отрицательной. Округление всегда вниз к минус бесконечности.",
    signed + """    if rate < 0:
        refund = amount * (-rate) // 100
        return amount + refund, -refund
    if rate == 100:
        return amount, 0
    fee = amount * rate // 100
    return amount - fee, fee
""", [(200,-10,(220,-20)),(101,20,(81,20))],
    {"negative_floor": (101,-10), "full_rate": (123,100)})

partial = HEADER.split("    #@ ensures fee:")[0]
add("04", "Комиссия равна floor(amount * rate / 100), но не более 500 копеек. "
    "При rate > 0 действует минимум 1 копейка. При rate = 0 комиссия нулевая. "
    "Продавец получает остаток. Вернуть (продавец, комиссия).",
    partial + """    #@ ensures cap: result[1] <= 500
    fee = amount * rate // 100
    if fee == 0:
        fee = 1
    elif fee > 500:
        fee = 499
    return amount - fee, fee
""", [(101,10,(91,10)),(1,1,(0,1))],
    {"zero_exemption": (500,0), "cap_value": (501,100)})

add("05", "Ставка задана в базисных пунктах от 0 до 10000. Платформа получает "
    "floor(amount * rate / 10000), продавец — остаток. Вернуть (продавец, платформа).",
    HEADER.replace("<= 100", "<= 10000").replace("// 100", "// 10000") + """    blocks = amount // 10000
    rest = amount - blocks * 10000
    fee = blocks * (rate // 100) * 100
    fee = fee + (rest * rate + 5000) // 10000
    return amount - fee, fee
""", [(10000,2000,(8000,2000)), (100,100,(99,1))],
    {"whole_blocks": (10000, 101), "tail_rounding": (1,5000)})

add("06", "На первые 1000 копеек начисляется rate процентов, на превышение — половина этой ставки. "
    "Сложить точные суммы и только потом округлить общую комиссию вниз до копейки. "
    "Вернуть (остаток продавца, комиссия). Сохранить контракт и поведение base_fee на его области. "
    "Все вызовы должны соблюдать requires.",
    """def base_fee(total: int, percent: int) -> int:
    #@ requires 1 <= total <= 1000
    #@ requires 0 <= percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


""" + partial + """    if amount <= 1001:
        fee = base_fee(amount, rate)
    else:
        fee = base_fee(1000, rate)
        fee = fee + (amount - 1000) * (rate // 2) // 100
    return amount - fee, fee
""", [(100,10,(90,10)), (2000,10,(1850,150))],
    {"helper_boundary": (1001,100), "fractional_rate": (1200,3)})

(BASE / "cases.json").write_text(json.dumps(CASES, ensure_ascii=False, indent=2)+"\n")
