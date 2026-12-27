def _px_shadow(original, candidate):
    import builtins
    import functools
    import logging
    import threading

    if candidate is original:
        return original

    # _try_totals declines unsupported inputs without consuming iterators.
    # Defer the Python replay to the single reference call below.
    skipped = builtins.object()
    candidate.__globals__["_px_original"] = lambda rows: skipped
    lock = threading.Lock()
    from typing import TypedDict

    class State(TypedDict):
        enabled: bool
        matched: int
        skipped: int
        reason: str | None

    state: State = {"enabled": True, "matched": 0, "skipped": 0, "reason": None}

    def snapshot():
        with lock:
            return state.copy()

    def disable(reason):
        with lock:
            if not state["enabled"]:
                return
            state.update({"enabled": False, "reason": reason})
        try:
            logging.getLogger("pyxiom.shadow").error(
                "Pyxiom disabled %s.%s (%s)",
                original.__module__,
                original.__name__,
                reason,
            )
        except builtins.Exception:
            pass  # Diagnostics must not change the application response.

    @functools.wraps(original)
    def checked(*args, **kwargs):
        with lock:
            enabled = state["enabled"]
        if not enabled:
            return original(*args, **kwargs)
        if not (
            (builtins.len(args) == 1 and not kwargs)
            or (
                not args
                and builtins.len(kwargs) == 1
                and original.__code__.co_varnames[0] in kwargs
            )
        ):
            return original(*args, **kwargs)
        try:
            actual = candidate(*args, **kwargs)
        except builtins.Exception:
            disable("native_error")
            return original(*args, **kwargs)
        if actual is skipped:
            with lock:
                state["skipped"] += 1
            return original(*args, **kwargs)
        try:
            expected = original(*args, **kwargs)
        except builtins.Exception:
            disable("python_error")
            raise
        if (
            builtins.type(actual) is not builtins.type(expected)
            or builtins.len(actual) != 2
            or builtins.type(actual[0]) is not builtins.int
            or builtins.type(actual[1]) is not builtins.int
            or actual != expected
        ):
            disable("mismatch")
        else:
            with lock:
                state["matched"] += 1
        return expected

    checked.__dict__["pyxiom_shadow"] = snapshot
    return checked
