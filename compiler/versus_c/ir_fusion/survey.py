"""Pass the compiler directory from the parent revision for a before/after run."""

import csv
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from cases import cases, rejected

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from nova01 import Compiler, Error
from versus_c.propagate import run
from versus_c.propagate.survey import sources


def build(root, mode, src):
    code = """
import sys
from MODE import optimize
c,_=optimize(sys.stdin.read(),fuse_lookup=True)
print(sum(t["fused"] for t in c.trace.values()))
print(c.build(library=True))
""".replace("MODE", mode)
    data = sp.check_output([sys.executable, "-c", code], cwd=root, input=src, text=True)
    fused, header = data.split("\n", 1)
    return int(fused), header


def check(root, mode):
    for group, items in [
        ("positive", cases()),
        ("negative", rejected()),
        ("corpus", sources()),
    ]:
        for name, src in items:
            try:
                Compiler(src, compact=False).build(library=True)
            except Error:
                if group != "corpus":
                    raise
                continue
            fused, header = build(root, mode, src)
            sp.run(
                ["cc", "-x", "c", "-std=c11", "-fsyntax-only", "-"],
                input=header,
                text=True,
                check=True,
            )
            yield (group, name), fused


def validate_large(previous):
    """Reuse the checked driver and inputs. No timing claims from a smoke test."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        run.inputs(d)
        programs = dict(cases())
        for name in ("original", "inline", "cached", "producer_let"):
            for root, mode in ((previous, "propagate01"), (ROOT, "ir01")):
                for n in run.WIDTHS:
                    src = (
                        programs[name]
                        .replace("% 65", f"% {n}")
                        .replace(" 194", f" {3 * n - 1}")
                    )
                    fused, header = build(root, mode, src)
                    if mode == "ir01":
                        assert fused == 1
                    (d / "generated.h").write_text(header)
                    sp.run(
                        [
                            "cc",
                            "-O3",
                            "-march=native",
                            "-I",
                            tmp,
                            "driver.c",
                            "bridge.c",
                            "-o",
                            d / "run",
                        ],
                        cwd=run.HERE,
                        check=True,
                    )
                    for size in run.SIZES:
                        sp.check_output([d / "run", d / f"data{n}_{size}"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 survey.py PATH_TO_PREVIOUS_COMPILER")
    previous = Path(sys.argv[1]).resolve()
    before = dict(check(previous, "propagate01"))
    now = dict(check(ROOT, "ir01"))
    assert before.keys() == now.keys()
    for group in ("positive", "negative", "corpus"):
        subset = [k for k in now if k[0] == group]
        print(
            group,
            len(subset),
            sum(before[k] for k in subset),
            sum(now[k] for k in subset),
        )
    validate_large(previous)
    with (HERE / "survey.csv").open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["group", "source", "previous", "ir"])
        writer.writerows([*key, before[key], now[key]] for key in now)
