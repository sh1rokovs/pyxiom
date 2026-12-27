import subprocess
import sys
import sysconfig

subprocess.run(
    [
        "rustc",
        "--edition=2024",
        "--crate-type=lib",
        "--emit=obj",
        "-O",
        "-C",
        "panic=abort",
        "-C",
        "relocation-model=pic",
        "kernel.rs",
        "-o",
        "kernel.o",
    ],
    check=True,
)
link = (
    ["-bundle", "-undefined", "dynamic_lookup"]
    if sys.platform == "darwin"
    else ["-shared"]
)
subprocess.run(
    [
        "cc",
        "-O3",
        "-pthread",
        "-fPIC",
        "-I",
        sysconfig.get_path("include"),
        "bridge.c",
        "kernel.o",
        *link,
        "-o",
        "pyxiom_native.so",
    ],
    check=True,
)
