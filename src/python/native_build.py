import os
import subprocess
import sys
import sysconfig
from pathlib import Path

if (
    sys.implementation.name != "cpython"
    or not (3, 12) <= sys.version_info[:2] <= (3, 14)
    or sysconfig.get_config_var("Py_GIL_DISABLED")
):
    sys.exit(
        "Native builds require CPython 3.12-3.14 with the GIL. Set PYXIOM_PYTHON to its executable."
    )

module = sys.argv[1]
include = sysconfig.get_path("include")
rust = ["rustc", "--edition=2024", "-O", "-C", "panic=abort", "kernel.rs"]

if sys.platform == "win32":
    subprocess.run(
        [
            os.environ["PYXIOM_CL"],
            "/nologo",
            "/std:c11",
            "/MD",
            "/O2",
            "/c",
            "/I",
            include,
            "bridge.c",
        ],
        check=True,
    )
    # Let rustc link its own 128-bit arithmetic helpers and the MSVC object.
    subprocess.run(
        [
            *rust,
            "--crate-type=cdylib",
            "-C",
            "link-arg=bridge.obj",
            "-L",
            str(Path(sys.base_prefix) / "libs"),
            "-o",
            module,
        ],
        check=True,
    )
else:
    subprocess.run(
        [*rust, "--crate-type=lib", "--emit=obj", "-C", "relocation-model=pic", "-o", "kernel.o"],
        check=True,
    )
    link = ["-bundle", "-undefined", "dynamic_lookup"] if sys.platform == "darwin" else ["-shared"]
    subprocess.run(
        [
            "cc",
            "-O3",
            "-pthread",
            "-fPIC",
            "-I",
            include,
            "bridge.c",
            "kernel.o",
            *link,
            "-o",
            module,
        ],
        check=True,
    )
