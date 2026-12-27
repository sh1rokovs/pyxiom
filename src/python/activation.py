# pyxiom: begin activation
def _px_activate(original, scalar, plan):
    import builtins
    import functools
    import hashlib
    import sys
    from pathlib import Path

    def verified(key):
        path, expected = plan[key]
        path = Path(path)
        if path.resolve() != path or not path.is_file():
            raise builtins.ValueError(key)
        data = path.read_bytes()
        if key == "caller":
            data, marker, tail = data.partition(b"\n\n# pyxiom: begin activation\n")
            if not marker or not tail.endswith(b"# pyxiom: end activation\n"):
                raise builtins.ValueError(key)
        if hashlib.sha256(data).hexdigest() != expected:
            raise builtins.ValueError(key)
        return data

    try:
        if sys.implementation.name != "cpython" or not (3, 12) <= sys.version_info[:2] <= (3, 14):
            return original
        if Path(original.__code__.co_filename).resolve() != Path(plan["caller"][0]):
            return original
        if Path(scalar.__code__.co_filename).resolve() != Path(plan["kernel"][0]):
            return original
        if scalar.__name__ != plan["scalar"]:
            return original
        verified("caller")
        verified("kernel")
        code = verified("wrapper")
        verified("library")
        path = plan["wrapper"][0]
        env = {"__file__": path, "__name__": original.__module__}
        builtins.exec(builtins.compile(code, path, "exec"), env)
        accelerated = env[plan["function"]]
        env["_px_original"] = original
        return functools.update_wrapper(accelerated, original)
    except builtins.Exception:
        return original
