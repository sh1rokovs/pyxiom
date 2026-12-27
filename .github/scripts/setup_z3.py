"""Install a pinned upstream binary for the two x64 CI runners."""

import hashlib
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "4.15.4"
ARCHIVES = {
    "linux": ("glibc-2.39", "a41b690e89c343931471506cdc6d957b6044a200fd2d240cc017432afdff7d3e"),
    "win32": ("win", "842ddadfd5a0612da8834da559502257895af88f103cd2c18ff76f3a4743e661"),
}


def main() -> None:
    platform, expected = ARCHIVES[sys.platform]
    name = f"z3-{VERSION}-x64-{platform}"
    temp = Path(os.environ["RUNNER_TEMP"])
    url = f"https://github.com/Z3Prover/z3/releases/download/z3-{VERSION}/{name}.zip"
    archive = temp / f"{name}.zip"
    urllib.request.urlretrieve(url, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise SystemExit("Z3 archive checksum mismatch")
    with zipfile.ZipFile(archive) as package:
        package.extractall(temp)
    lib = temp / name / "bin"
    if sys.platform == "linux":
        (lib / "z3").chmod(0o755)
    with open(os.environ["GITHUB_PATH"], "a", encoding="utf-8") as path:
        print(lib, file=path)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
        print(f"Z3_LIBRARY_PATH_OVERRIDE={lib}", file=env)
        print(f"Z3_SYS_Z3_VERSION={VERSION}", file=env)
        print(f"PYXIOM_PYTHON={sys.executable}", file=env)
        if sys.platform == "linux":
            print(f"LD_LIBRARY_PATH={lib}", file=env)


if __name__ == "__main__":
    main()
