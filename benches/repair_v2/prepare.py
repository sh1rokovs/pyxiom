"""Independent reference formulas, faulty implementations and fixed probes."""

import itertools
import json
import random
import textwrap
from pathlib import Path

BASE = Path(__file__).resolve().parent
SPECS = {}
HELPER = """def round_fee(numerator: int, unit: int) -> int:
    #@ requires numerator >= 0 and unit == 100
    #@ ensures exact: result == (numerator + 50) // 100
    return (numerator + 50) // 100


"""
FLOOR = """def charge(total: int, percent: int) -> int:
    #@ requires total > 0 and 0 < percent <= 100
    #@ ensures exact: result == total * percent // 100
    return total * percent // 100


"""


def add(title, rule, oracle, body, probes, contracts="", helper="", lo=0, hi=100):
    key = f"{len(SPECS) + 1:02d}"
    signature = "def split_payment(amount: int, rate: int) -> tuple[int, int]:\n"
    spec = f"""    #@ requires amount > 0 and {lo} <= rate <= {hi}
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures bounds: -amount <= result[1] <= amount and result[0] >= 0
"""
    extra = "".join(
        f"    #@ ensures rule{i}: {s}\n" for i, s in enumerate(contracts.splitlines())
    )
    source = (
        helper
        + signature
        + spec
        + extra
        + textwrap.indent(textwrap.dedent(body).strip() + "\n", "    ")
    )
    SPEC = {
        "title": title,
        "rule": rule + f" Область: amount > 0, {lo} <= rate <= {hi}. "
        "Вернуть (amount минус комиссия, комиссия). Соблюдай requires и ensures всех функций, "
        "включая вспомогательные. Все суммы в копейках. // означает округление вниз.",
        "probes": probes,
        "lo": lo,
        "hi": hi,
        "source": source,
        "oracle": oracle,
    }
    SPECS[key] = SPEC


add(
    "Прогрессивная комиссия",
    "Первые 997 облагаются по rate%, превышение по rate/3 процентов. Сложи точно и округли вниз один раз. При rate=0 комиссия 0.",
    lambda a, r: (min(a, 997) * 3 * r + max(0, a - 997) * r) // 300,
    """
    if rate == 0:
        return amount, 0
    if amount <= 998:
        fee = charge(amount, rate)
    else:
        tail = (amount - 997) * (rate // 3) // 100
        fee = charge(997, rate) + tail
    return amount - fee, fee
""",
    {"boundary": (998, 100), "rate_precision": (1297, 1), "carry": (1006, 3)},
    "amount > 997 or result[1] == amount * rate // 100\namount <= 997 or result[1] == (1994 + amount) * rate // 300",
    FLOOR,
)

add(
    "Двойной предел",
    "Если rate ноль или сумма меньше 17 при rate до 8 включительно — бесплатно. Иначе процент от суммы округлить вниз, далее минимум 3 и максимум 257, но не выше самой суммы.",
    lambda a, r: 0 if not r or a < 17 and r <= 8 else min(a, 257, max(3, a * r // 100)),
    """
    if rate == 0 or amount <= 17 and rate <= 8:
        return amount, 0
    fee = charge(amount, rate)
    if fee < 3:
        fee = 3
    if fee > 257:
        fee = 256
    return amount-fee, fee
""",
    {"waiver_end": (17, 8), "micro": (1, 90), "limit": (300, 100)},
    "0 <= result[1] <= 257\nnot (rate == 0 or amount < 17 and rate <= 8) or result[1] == 0",
    FLOOR,
)

add(
    "Банковское округление",
    "rate в процентах. Округляй до ближайшей целой копейки, ровно половину — к чётному целому. Если сумма от 5000 и ставка до 5 включительно, после округления вычти 2, но не ниже нуля.",
    lambda a, r: max(
        0, round_half_even(a * r, 100) - (2 if a >= 5000 and r <= 5 else 0)
    ),
    """
    n = amount * rate
    fee = round_fee(n, 100)
    if n - n // 100 * 100 == 50 and fee == 2 * (fee // 2):
        fee = fee - 1
    if amount > 5000 and rate <= 5:
        fee = fee - 2
    return amount-fee, fee
""",
    {"even_tie": (1, 50), "discount_edge": (5000, 5), "zero": (5001, 0)},
    "result[1] >= 0\nrate != 0 or result[1] == 0",
    HELPER,
)

add(
    "Возврат покупателю",
    "rate — процент со знаком. Для отрицательных ставок округляй от нуля, но размер возврата не больше 83. Для положительных — вниз, минимум 1. При нуле или при сумме 1 и отрицательной ставке комиссии нет.",
    lambda a, r: (
        0
        if r == 0 or a == 1 and r < 0
        else max(-83, a * r // 100)
        if r < 0
        else max(1, a * r // 100)
    ),
    """
    if rate == 0 or amount == 1:
        return amount, 0
    if rate < 0:
        fee = -(amount * (-rate) // 100)
        if fee < -83:
            fee = -82
    else:
        fee = amount * rate // 100
        if fee == 0:
            fee = 1
    return amount-fee, fee
""",
    {"one_positive": (1, 1), "negative_floor": (2, -1), "refund_cap": (100, -100)},
    "rate <= 0 or result[1] > 0\nresult[1] >= -83\nrate >= 0 or amount == 1 or result[1] == amount * rate // 100 or result[1] == -83",
    lo=-100,
)

add(
    "Пороговый кэшбэк",
    "Базовая комиссия floor(amount*rate/100). Если сумма кратна 7 и ставка от 1 до 19, вернуть покупателю четверть комиссии с округлением возврата вниз. Для остальных покупок от 2000 при ставке до 40 вычесть 11 копеек. Итог неотрицателен.",
    lambda a, r: max(
        0,
        a * r // 100
        - (
            a * r // 100 // 4
            if a % 7 == 0 and 1 <= r <= 19
            else 11
            if a >= 2000 and r <= 40
            else 0
        ),
    ),
    """
    fee = amount * rate // 100
    if amount == amount // 7 * 7 and 1 <= rate < 19:
        fee = fee * 3 // 4
    if amount >= 2000 and rate <= 40:
        fee = fee - 11
    if fee < 0:
        fee = 0
    return amount-fee, fee
""",
    {"rate_edge": (700, 19), "round_discount": (105, 1), "priority": (2100, 8)},
    "0 <= result[1] <= amount * rate // 100",
)

add(
    "Расчёт в базисных пунктах",
    "Ставка в базисных пунктах. До суммы 10000 включительно округляй комиссию вверх, свыше — вниз. Для сумм свыше 10000 и ставки меньше 100 действуют минимум 2 и максимум 150, кроме нулевой ставки, когда всегда бесплатно.",
    lambda a, r: (
        (a * r + 9999) // 10000
        if a <= 10000
        else min(150, max(2, a * r // 10000))
        if 0 < r < 100
        else a * r // 10000
    ),
    """
    if amount <= 10000:
        fee = (amount * rate + 9998) // 10000
    else:
        fee = amount * rate // 10000
        if rate <= 100:
            if fee < 2:
                fee = 2
            elif fee > 150:
                fee = 150
    return amount-fee, fee
""",
    {"ceil": (1, 1), "free": (10001, 0), "rate_edge": (30000, 100)},
    "rate != 0 or result[1] == 0\namount > 10000 or result[1] == (amount * rate + 9999) // 10000\namount <= 10000 or rate < 100 or result[1] == amount * rate // 10000",
    hi=10000,
)

add(
    "Скидка на превышение",
    "Первые 500 бесплатны. Следующие 700 по rate%, всё свыше 1200 по половине ставки. Сложить точно и округлить один раз вверх. Если rate=0, бесплатно.",
    lambda a, r: (
        (min(700, max(a - 500, 0)) * 2 * r + max(a - 1200, 0) * r + 199) // 200
    ),
    """
    if amount < 500 or rate == 0:
        return amount, 0
    if amount <= 1200:
        fee = ((amount - 499) * rate + 99) // 100
    else:
        fee = 7 * rate + (amount - 1200) * (rate // 2) // 100
    return amount-fee, fee
""",
    {"threshold": (500, 100), "round_up": (1201, 2), "half_rate": (1400, 1)},
    "amount > 500 or result[1] == 0\namount <= 500 or amount > 1200 or result[1] == ((amount - 500) * rate + 99) // 100\namount <= 1200 or result[1] == ((amount + 200) * rate + 199) // 200",
)

add(
    "Два канала",
    "При ставках 1–25 и сумме от 40 до 400 включительно начисляй floor(rate% от суммы) плюс 3. При ставках 75–100 действует верхняя граница 60. В остальных случаях просто floor(rate% от суммы).",
    lambda a, r: (
        a * r // 100 + 3
        if 1 <= r <= 25 and 40 <= a <= 400
        else min(60, a * r // 100)
        if r >= 75
        else a * r // 100
    ),
    """
    if not rate:
        return amount, 0
    fee = charge(amount, rate)
    if 1 <= rate <= 25 and 40 < amount <= 400:
        fee = fee + 2
    elif rate > 75 and fee > 60:
        fee = 60
    return amount-fee, fee
""",
    {"lower_bound": (40, 20), "markup": (80, 10), "cap_rate": (200, 75)},
    "rate < 75 or result[1] <= 60\nnot (1 <= rate <= 25 and 40 <= amount <= 400) or result[1] == amount * rate // 100 + 3",
    FLOOR,
)

add(
    "Льготные пакеты",
    "За каждый полный блок 37 копеек начислить 2 копейки. На хвост начислить rate% с округлением к ближайшей копейке, половины вверх. Если блоков от 10, первые два блока бесплатны. Правило для блоков действует и при rate=0.",
    lambda a, r: 2 * (a // 37 - 2 * (a >= 370)) + (a % 37 * r + 50) // 100,
    """
    blocks = amount // 37
    rest = amount - blocks * 37
    fee = blocks * 2
    if blocks > 10:
        fee = fee - 2
    fee = fee + (rest * rate + 49) // 100
    return amount-fee, fee
""",
    {"ten_blocks": (370, 0), "two_free": (407, 0), "tie": (1, 50)},
    "amount >= 370 or result[1] == amount // 37 * 2 + ((amount - amount // 37 * 37) * rate + 50) // 100",
)

add(
    "Расщепление платежа",
    "Сумму разбей на две части, первая floor(amount/3), вторая остаток. На первую начисляй rate%, на вторую (100-rate)%. Каждую комиссию отдельно округлить вниз. Не вызывать charge с нулём.",
    lambda a, r: (a // 3) * r // 100 + (a - a // 3) * (100 - r) // 100,
    """
    first = (amount + 1) // 3
    second = amount - first
    left = 0
    right = 0
    if rate > 0:
        left = charge(first, rate)
    if rate < 99:
        right = charge(second, 100 - rate)
    return amount - left - right, left + right
""",
    {"third": (5, 100), "empty": (1, 20), "complement": (300, 99)},
    "result[1] == (amount // 3) * rate // 100 + (amount - amount // 3) * (100 - rate) // 100",
    FLOOR,
)


def round_half_even(n, d):
    q, r = divmod(n, d)
    return q + int(2 * r > d or 2 * r == d and q % 2 != 0)


def net(a, r):
    initial = a * r // 100
    after = initial - (initial * 17 // 100)
    return max(0, after - 3) if a % 10 == 0 and r >= 10 else after


add(
    "Налог и купон",
    "Из комиссии floor(amount * rate / 100) вычесть налог floor(17% от комиссии). Затем вычесть 3 копейки, если сумма кратна 10 и ставка от 10 включительно. Итог ограничить снизу нулём.",
    net,
    """
    fee = amount * rate // 100
    fee = fee * 83 // 100
    if rate > 10 and amount == amount // 10 * 10:
        fee = fee - 3
    return amount - fee, fee
""",
    {"tax": (101, 1), "coupon_edge": (1000, 10), "floor": (10, 11)},
    "result[1] >= 0 and result[1] <= amount * rate // 100",
)

add(
    "Чередование интервалов",
    "Для ставки от 1 до 100: интервалы по 250 копеек, первый 1..250. В нечётных интервалах округлить процент от всей суммы вниз, в чётных вверх. В интервалах начиная с пятого комиссия ограничена 700. При ставке 0 всегда бесплатно.",
    lambda a, r: min(
        700 if a > 1000 else a, (a * r + (99 if (a - 1) // 250 % 2 else 0)) // 100
    ),
    """
    block = amount // 250
    n = amount * rate
    if block == block // 2 * 2:
        fee = n // 100
    else:
        fee = (n + 100) // 100
    if amount >= 1000 and fee > 700:
        fee = 700
    return amount - fee, fee
""",
    {"partition": (250, 1), "ceiling": (300, 0), "cap_edge": (1000, 100)},
    "rate != 0 or result[1] == 0\namount <= 1000 or result[1] <= 700",
)

add(
    "Два порога возврата",
    "Ставка от -100 до 100. При отрицательной ставке вернуть ближайшее целое к amount*abs(rate)/100, половина вверх по модулю, максимум 101. При положительной удержать округлённый вверх процент, максимум 303. При нуле бесплатно.",
    lambda a, r: (
        -min(101, (a * (-r) + 50) // 100) if r < 0 else min(303, (a * r + 99) // 100)
    ),
    """
    if rate < 0:
        fee = (amount * rate + 50) // 100
        if fee < -101:
            fee = -100
    else:
        fee = amount * rate // 100
        if fee > 303:
            fee = 303
    return amount - fee, fee
""",
    {"negative_tie": (1, -50), "negative_limit": (200, -100), "positive_ceil": (1, 1)},
    "-101 <= result[1] <= 303\nrate >= 0 or result[1] == -101 or result[1] == -((amount * (-rate) + 50) // 100)\nrate < 0 or result[1] == 303 or result[1] == (amount * rate + 99) // 100",
    lo=-100,
)

add(
    "Ставка после скидки",
    "При сумме от 1500 и ставке от 5 включительно уменьшить ставку на 5 процентных пунктов. Комиссию по полученной ставке округлить вниз. Только при положительной итоговой ставке начислить сервисный сбор 2. Комиссия со сбором не выше суммы.",
    lambda a, r: effective(a, r - 5 if a >= 1500 and r >= 5 else r),
    """
    if amount > 1500 and rate >= 5:
        rate = rate - 5
    fee = amount * rate // 100
    if fee > 0:
        fee = fee + 2
    if fee > amount:
        fee = amount - 1
    return amount - fee, fee
""",
    {"threshold": (1500, 6), "tiny": (5, 1), "cap": (3, 100)},
    "rate != 0 or result[1] == 0\namount < 1500 or rate != 5 or result[1] == 0",
)


def effective(a, r):
    return min(a, a * r // 100 + (2 if r > 0 else 0))


add(
    "Квартальный тариф",
    "Каждая полная сотня приносит rate копеек. Каждая четвёртая полная сотня бесплатна. Неполный остаток тарифицируется всегда, по rate% с округлением вверх. Если сумма ровно кратна 400, дополнительно вернуть одну копейку из комиссии, но не ниже нуля.",
    lambda a, r: max(
        0, (a // 100 - a // 400) * r + (a % 100 * r + 99) // 100 - int(a % 400 == 0)
    ),
    """
    blocks = amount // 100
    bonus = (blocks + 1) // 4
    rest = amount - 100 * blocks
    fee = (blocks - bonus) * rate + rest * rate // 100
    if amount == amount // 400 * 400:
        fee = fee - 1
    return amount - fee, fee
""",
    {"early_free": (300, 2), "tail": (1, 1), "free_negative": (400, 0)},
    "result[1] >= 0\namount == amount // 400 * 400 or result[1] == (amount // 100 - amount // 400) * rate + ((amount - 100 * (amount // 100)) * rate + 99) // 100",
)

add(
    "Бесплатные категории",
    "Не брать комиссию при ставке ноль, а также для сумм не более 99 при ставках ровно 7 и 13. Остальные платят процент с округлением половин вверх. За суммы больше 999 добавить одну копейку, но не выйти за сумму.",
    lambda a, r: (
        0
        if not r or a <= 99 and r in (7, 13)
        else min(a, (a * r + 50) // 100 + int(a > 999))
    ),
    """
    if not rate or amount <= 99 and rate == 7 or rate == 13:
        return amount, 0
    fee = round_fee(amount * rate, 100)
    if amount >= 999 and fee < amount:
        fee = fee + 2
    return amount-fee, fee
""",
    {"scope": (200, 13), "markup_boundary": (999, 1), "markup": (1001, 10)},
    "not (rate == 0 or amount <= 99 and (rate == 7 or rate == 13)) or result[1] == 0\nrate == 0 or amount <= 999 or result[1] == amount or result[1] == (amount * rate + 50) // 100 + 1",
    HELPER,
)

add(
    "Очередность льгот",
    "Комиссия округляется вниз от amount*rate/100. Когда сумма кратна 11, от комиссии вычитают 10% с округлением вычета вниз. Иначе, если сумма кратна 5 или ставка 33, вычитают 7 копеек. Обе скидки применять нельзя. Итог не меньше нуля.",
    lambda a, r: max(
        0,
        a * r // 100
        - (a * r // 1000 if a % 11 == 0 else 7 if a % 5 == 0 or r == 33 else 0),
    ),
    """
    fee = amount * rate // 100
    if amount == amount // 11 * 11:
        fee = fee - (fee + 9) // 10
    if amount == amount // 5 * 5 and rate == 33:
        fee = fee - 7
    if fee < 0:
        fee = 0
    return amount - fee, fee
""",
    {"rebate": (11, 10), "alternative": (101, 33), "precedence": (275, 33)},
    "0 <= result[1] <= amount * rate // 100\namount != amount // 11 * 11 or result[1] == amount * rate // 100 - amount * rate // 1000",
)

add(
    "Лимит на период",
    "Ставка в процентах. До 250 копеек включительно бесплатно. На остальное floor(rate% от превышения), при rate от 50 включительно минимум 9. Результат ограничен превышением и потолком 180 для ставок ниже 50, 360 для остальных.",
    lambda a, r: min(
        max(0, a - 250),
        180 if r < 50 else 360,
        max(9 if r >= 50 else 0, (a - 250) * r // 100),
    ),
    """
    if amount <= 250:
        return amount, 0
    extra = amount - 250
    fee = extra * rate // 100
    if rate > 50 and fee < 9:
        fee = 9
    if rate <= 50 and fee > 180:
        fee = 180
    elif fee > 360:
        fee = 360
    return amount - fee, fee
""",
    {"minimum_edge": (260, 50), "small_extra": (251, 55), "ceiling_edge": (1000, 50)},
    "amount > 250 or result[1] == 0\namount <= 250 or result[1] <= amount - 250\nrate >= 50 or result[1] <= 180",
)

add(
    "Копейки в валюте",
    "При ставке до 50 включительно берём rate процентов от всей суммы, округляя до ближайших 5 копеек (ровно посередине вверх). При большей ставке округляем процент вниз до целой копейки. При сумме меньше 10 и положительной ставке минимум 1. Никогда не брать больше суммы.",
    lambda a, r: min(
        a,
        max(
            1 if a < 10 and r > 0 else 0,
            5 * ((a * r + 250) // 500) if r <= 50 else a * r // 100,
        ),
    ),
    """
    if rate < 50:
        fee = ((amount * rate + 249) // 500) * 5
    else:
        fee = amount * rate // 100
    if amount <= 10 and rate > 0 and fee == 0:
        fee = 1
    if fee > amount:
        fee = amount
    return amount - fee, fee
""",
    {"rate_edge": (12, 50), "round_tie": (25, 10), "small_edge": (10, 1)},
    "rate <= 50 or amount < 10 or result[1] == amount * rate // 100\nrate > 50 or amount < 10 or result[1] == ((amount * rate + 250) // 500) * 5",
)

add(
    "Три ступени",
    "Ставка в процентах. Первые 101 копейку тарифицировать полностью, следующие 202 по половине, остаток по четверти ставки. Округлить один раз вниз после суммирования. За суммы строго больше 303 при ставке от 1 до 9 включительно добавить 1 копейку.",
    lambda a, r: (
        ((4 * min(a, 101) + 2 * min(202, max(0, a - 101)) + max(0, a - 303)) * r) // 400
        + int(a > 303 and 1 <= r <= 9)
    ),
    """
    if amount <= 101:
        fee = amount * rate // 100
    elif amount <= 303:
        fee = 101 * rate // 100 + (amount - 101) * rate // 200
    else:
        fee = (808 * rate + (amount - 303) * (rate // 4) * 4) // 400
        if 0 < rate < 9:
            fee = fee + 1
    return amount - fee, fee
""",
    {"joint_round": (102, 99), "quarter": (703, 3), "service_boundary": (304, 9)},
    "amount > 101 or result[1] == amount * rate // 100\namount <= 101 or amount > 303 or result[1] == (amount + 101) * rate // 200\namount <= 303 or not (1 <= rate <= 9) or result[1] == (amount + 505) * rate // 400 + 1",
)


def grid(key):
    s = SPECS[key]
    rng = random.Random(9240 + int(key))
    amounts = set(range(1, 21)) | {2**63 - 1, 10**42 + 7}
    for pivot in [
        25,
        37,
        40,
        50,
        99,
        100,
        101,
        200,
        250,
        257,
        300,
        303,
        370,
        400,
        500,
        700,
        997,
        999,
        1000,
        1200,
        1500,
        2000,
        5000,
        10000,
    ]:
        amounts.update([pivot - 1, pivot, pivot + 1])
    rates = (
        range(s["lo"], s["hi"] + 1)
        if s["hi"] <= 100
        else [0, 1, 2, 49, 50, 99, 100, 101, 999, 4999, 5000, 5001, 9999, 10000]
    )
    points = set(itertools.product(amounts, rates)) | set(s["probes"].values())
    points.update(
        (rng.randint(1, 10**14), rng.randint(s["lo"], s["hi"])) for _ in range(2000)
    )
    return sorted(points)


def build():
    cases = {}
    for k, s in SPECS.items():
        env = {}
        exec(s["source"], env)  # noqa: S102 - reviewed local fixtures
        if "charge" in env:

            def charge(a, r):
                assert a > 0 and 0 < r <= 100
                return a * r // 100

            env["charge"] = charge

        def correct(a, r, s=s, env=env):
            fee = s["oracle"](a, r)
            try:
                return env["split_payment"](a, r) == (a - fee, fee)
            except AssertionError:
                return False

        conditions = [
            compile(line.split(": ", 1)[1], "contract", "eval")
            for line in s["source"].split("def split_payment")[1].splitlines()
            if "#@ ensures" in line
        ]
        for a, r in grid(k):
            fee = s["oracle"](a, r)
            values = {"amount": a, "rate": r, "result": (a - fee, fee)}
            assert all(eval(c, {"__builtins__": {}}, values) for c in conditions), (
                k,
                a,
                r,
            )
        misses = [name for name, point in s["probes"].items() if correct(*point)]
        assert not misses, (k, misses)
        tests = []
        for a, r in [
            (100, 10),
            (1000, 20),
            (200, 10),
            (50, 20),
            (300, 30),
            (2000, 20),
            (100, 0),
            (1, 0),
            (300, 100),
            (750, 8),
            (1000, 0),
            (1000, 100),
        ]:
            if correct(a, r):
                tests.append((a, r, env["split_payment"](a, r)))
            if len(tests) == 2:
                break
        assert len(tests) == 2, k
        cases[k] = {
            field: s[field] for field in ["title", "rule", "probes", "lo", "hi"]
        } | {"examples": tests}
        (BASE / "cases" / (k + ".py")).write_text(s["source"])
    (BASE / "cases.json").write_text(
        json.dumps(cases, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    build()
