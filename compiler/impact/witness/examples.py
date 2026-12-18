"""Named fixtures also used by the CLI verification."""
from impact.paths import cases as paths
from impact.reuse import cases
from impact.staged import cases as staged
from trials.tasks import render

NAMES = ("repeat", "double", "same", "edge", "middle", "cancel", "dependent", "bounded",
         "between", "moved", "late", "large", "bad", "changed", "renamed", "unreachable")


def texts(name):
    if name in ("repeat", "double", "edge"):
        return paths.sources(name)[:2]
    if name in ("same", "dependent", "bounded", "cancel"):
        return cases.sources(name)[:2]
    if name == "middle":
        return staged.sources(name)[:2]
    body = "let v = core(x)\nreturn v + core(x / 2)"
    if name == "between":
        body = "let v = core(x)\nreturn 9 / v + core(x / 2)"
        targets = ("return 0 / x", "return 1 / x")
    elif name in ("moved", "late"):
        body = "let v = core(x)\nreturn (v + core(x / 2)) / v"
        old = "return x" if name == "moved" else "if x == 317 { return 0 }\nreturn 1"
        targets = (old, "\n"+old)
    elif name == "large":
        body = "let v = core(x)\nreturn v + (v % 1)"
        targets = ("return 18446744073709551615", "return 18446744073709551614")
    elif name == "bad":
        targets = ("return x", "return missing")
    elif name == "changed":
        return tuple(render(dict(core="return x", output=body+suffix)) for suffix in ("", " + 1"))
    elif name == "renamed":
        return tuple(render(dict(fee=f"return x % {n}", total=body.replace("core", "fee"))) for n in (3, 5))
    elif name == "unreachable":
        body = "let v = core(x % 8)\nreturn v + v"
        targets = ("return x", "if x == 8 { return 123 }\nreturn x")
    else:
        raise ValueError(name)
    return tuple(render(dict(core=t, output=body)) for t in targets)
