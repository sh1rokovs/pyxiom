"""Independent integer optimization exercises. No network for fixture generation."""

from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports/optimizer"
HEADER = """def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0 and 0 <= rate <= 100
    #@ ensures conservation: result[0] + result[1] == amount
"""
BODIES = [
    "fee = amount * rate // 100\npayout = amount - amount * rate // 100\nreturn payout, fee",
    "n = amount * rate\nfee = (n + 50) // 100\nreturn amount - (amount * rate + 50) // 100, fee",
    "blocks = (amount + 36) // 37\nfee = blocks * 2 + (amount - ((amount + 36) // 37 - 1) * 37) * rate // 100\nreturn amount - fee, fee",
    "x = amount * rate + 99\nf = x // 100\nreturn amount - (amount * rate + 99) // 100, f",
    "x = amount // 10\ny = amount // 10 * rate // 10\nf = y + x // 50\nreturn amount-f,f",
    "discarded = (amount * rate + 99) // 100\nf = amount * rate // 100\nreturn amount-f, f",
    "n = amount * rate\nf = (n + 50) // 100\nf = (n + 49) // 100\nreturn amount-f,f",
    "extra = amount * 3\nother = extra * rate // 100\nf = amount // 5\nreturn amount-f, f",
    "f = amount * 1 * (rate + 0) // 100\nreturn amount-f-0, f * 1",
    "n = (amount + 0) * (rate - 0) // 1\nf = (n + 2 * 25) // 100\nreturn amount-f, f",
    "if amount <= 0:\n    return 0, amount\nf = amount * rate // 100\nreturn amount-f, f",
    "if rate > 100:\n    return 0, amount\nreturn amount, 0",
    "if rate >= 0:\n    return amount-rate,rate\nreturn amount,0",
    "if amount * rate < 0:\n    return 0,amount\nelse:\n    return amount-1,1",
    "if rate == 0:\n    return amount,0\nelse:\n    return amount,0",
    "if amount < 500:\n    f = amount * rate // 100\nelse:\n    f = amount * rate // 100\nreturn amount-f,f",
    "if rate == 0:\n    return amount, 0\nf = amount * rate // 100\nreturn amount-f, f",
    "if amount < 1000:\n    return amount,0\nreturn amount-rate,rate",
    "f = (amount * rate + 50) // 100\nreturn amount-f, f",
    "n = amount * rate\nrate = rate + 1\nf = (n + amount * rate) // 200\nreturn amount-f, f",
]


def freeze():
    dst = OUT / "original"
    dst.mkdir()
    for i, body in enumerate(BODIES, 1):
        (dst / f"{i:02d}.py").write_text(
            HEADER + "".join("    " + line + "\n" for line in body.splitlines())
        )


def run():
    sys.path.insert(0, str(ROOT / "benches/repair_v5"))
    import experiment

    def inputs(dest, k, arm):
        return {"payments.py": (dest / "original" / (k + ".py")).read_bytes()}, (
            "Оптимизируй время выполнения split_payment на CPython 3.12 для обычных целых. "
            "Меняй только тело функции в payments.py. Сохрани сигнатуру, все директивы #@ и точную пару результатов для всех допустимых входов. "
            "Используй присваивания, if, return, +, -, *, // на положительную константу. Никаких импортов в файле. "
            "Если улучшений нет, оставь код как есть. Не обращайся к внешним источникам. В конце кратко укажи правку."
        )

    experiment.inputs = inputs
    (OUT / "control").mkdir()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(
            pool.map(
                lambda k: experiment.trial(OUT, k, "control"),
                [f"{i:02d}" for i in range(1, 21)],
            )
        )


if __name__ == "__main__":
    {"freeze": freeze, "run": run}[sys.argv[1]]()
