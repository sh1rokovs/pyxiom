"""Remove the comparison tool from the benchmark server's actual MCP allowlist."""

from pathlib import Path
import tempfile
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from experiment7 import v6, inputs

ROOT = v6.ROOT


def build():
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        shutil.copytree(ROOT / "src", path / "src")
        shutil.copyfile(ROOT / "Cargo.lock", path / "Cargo.lock")
        manifest = (ROOT / "Cargo.toml").read_text().split("[[bench]]")[0]
        (path / "Cargo.toml").write_text(
            manifest + "\n" + '[[bin]]\nname="pyxiom-no-git"\npath="src/main.rs"\n'
        )
        mcp = path / "src/mcp.rs"
        source = mcp.read_text()
        start = source.index('    (\n        "compare_behavior",')
        end = source.index('    (\n        "generalize_requirements",', start)
        source = source[:start] + source[end:]
        source = source.replace("; 9] = [", "; 8] = [").replace(
            "Choose one of files, directory, file or base. Never combine file and base here. Use compare_behavior for semantic Git comparison.",
            "Pass files, directory, file, or omit for Git changes vs HEAD.",
        )
        assert "; 8] = [" in source
        mcp.write_text(source)
        subprocess.run(
            [
                "cargo",
                "build",
                "--release",
                "--offline",
                "--locked",
                "--bin",
                "pyxiom-no-git",
                "--target-dir",
                ROOT / "target",
            ],
            cwd=path,
            check=True,
        )
    return ROOT / "target/release/pyxiom-no-git"


def run(dest):
    v6.base.BIN = ROOT / "target/release/pyxiom-no-git"
    v6.prev.inputs = inputs
    (dest / "baseline").mkdir()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda k: v6.prev.trial(dest, k, "baseline"), v6.base.CASES))


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build()
    else:
        run(Path(sys.argv[1]).resolve())
