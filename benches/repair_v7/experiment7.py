"""Fresh control, rules and rules plus Git comparison, with frozen v6 inputs."""

import itertools
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "repair_v6"))
import experiment6 as v6

ARMS = ("control", "rules", "git")
ORDERS = list(itertools.permutations(ARMS))
OLD = v6.ROOT / "reports/repair_v6"
EXTRA = " Также вызови MCP pyxiom.compare_behavior с file=payments.py и base=HEAD для итоговой правки. Проверь, что replay_payment эквивалентна, контракты сохранены, а изменение split_payment соответствует заявке."


def inputs(dest, k, arm):
    files, prompt = v6.inputs(dest, k, "rules" if arm in ("git", "baseline") else arm)
    return files, prompt + (EXTRA if arm == "git" else "")


def run(dest):
    shutil.copytree(OLD / "rules_input", dest / "rules_input")
    shutil.copytree(v6.fixture_dir(OLD), dest / "fixtures")
    for name in ("reviews.json", "manifest.json"):
        shutil.copyfile(OLD / name, dest / name)
    for arm in ARMS:
        (dest / arm).mkdir()
    for k in v6.base.CASES:
        assert inputs(dest, k, "git")[0] == inputs(OLD, k, "rules")[0]
    v6.prev.inputs = inputs

    def triple(k):
        for arm in ORDERS[(int(k) - 1) % 6]:
            v6.prev.trial(dest, k, arm)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(triple, v6.base.CASES))


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
