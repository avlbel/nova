"""Ordinary Nova. Distinguish an input check, a wide tail and an explicitly bounded field."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
import signal
import subprocess as sp
from array import array
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from trials.fields.measure import ORDERS
from trials.pick import programs
from trials.repair.native import invoke
from trials.weave.oracle import MANUAL
from versus_c.residue.series import Case, Study

HERE = Path(__file__).resolve().parent
LIMIT = (1 << 64) - 1
SEED = 191262
FORMS = ("wide", "typed", "field")
PEERS = ("cpp", "rust", "go", "goose")
TASKS = {"band": (8, 0), "pair": (128, 4)}
LOOP = """fn classes(xs: &Array<usize>, dst: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < xs.len {
        dst[i] = rule(xs[i])
        i = i + 1
    }
    return i
}
"""


def rule(task, form):
    d, b = TASKS[task]
    arg = "int[0..4095]" if form == "typed" else "usize"
    low = f" + x % {b}" if b else ""
    cut = f" % {4096 // d}" if form == "field" else ""
    return f"fn rule(x: {arg}) -> usize {{\nreturn 4096{low} + x / {d}{cut} * {d}\n}}\n"


def mask(task):
    return {"band": 4088, "pair": 3971}[task]


def oracle(task, x, form):
    if form == "typed" and x > 4095:
        return "1:1: Nova trap: range int[0..4095]"
    if form == "wide" and x > LIMIT - 4096:
        return "2:8: Nova trap: overflow"
    v = 4096 + (x & mask(task))
    return v + ((x >> 12) << 12 if form == "wide" else 0)


def reference(task, mode, formula):
    def generate(m, template=MANUAL):
        if mode in ("c", "cpp"):
            return template.replace("FORMULA", formula)
        begin = template.index("    if x == 0")
        end = template.index("\n}", begin)
        ret = "" if mode == "rust" else "return "
        term = ";" if mode == "goose" else ""
        return template[:begin] + "    " + ret + formula + term + template[end:]

    return programs.source(task, mode, "", manual=generate)


def manual(task, form):
    if form == "field":
        return reference(task, "c", f"4096 + (x & {mask(task)})")
    cutoff = "SIZE_MAX-4096" if form == "wide" else "4095"
    msg = oracle(task, LIMIT, form)
    expr = f"4096 + (x & ~(size_t){4095 - mask(task)})"
    check = f'if (x > {cutoff}) {{ fputs("{msg}\\n",stderr); abort(); }}'
    return "#include <stdint.h>\n#include <stdio.h>\n#include <stdlib.h>\n" + MANUAL.replace(
        "dst[i]=FORMULA;", check + "\n        dst[i]=" + expr + ";"
    )


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str
    form: str

    def generate(self):
        if self.mode in FORMS:
            return Compiler(self.text).build(True) + programs.BRIDGE
        return self.text


def fail(exe, values, message):
    p = sp.run(
        [exe, str(len(values)), "1"],
        cwd=exe.parent,
        input=array("Q", values).tobytes(),
        capture_output=True,
        timeout=30,
    )
    assert p.returncode == -signal.SIGABRT and not p.stdout
    assert p.stderr == (message + "\n").encode(), (exe.name, p.stderr, message)


def verify(task, exe, kernel):
    form = kernel.form
    last = {"wide": LIMIT - 4096, "typed": 4095, "field": LIMIT}[form]
    rng = Random(191263)
    for xs in (
        [],
        [0],
        [1],
        [4095],
        list(range(4096)),
        [last - 1, last],
        [rng.randint(0, last) for _ in range(4096)],
    ):
        assert invoke(exe, xs)[0] == [oracle(task, x, form) for x in xs]
    if last < LIMIT:
        for xs in ([last + 1], [LIMIT], [last, 0, last + 1], [LIMIT, last + 1], [last + 1, LIMIT]):
            fail(exe, xs, oracle(task, xs[-1], form))


def vectors(size=4096, seed=SEED):
    rng = Random(seed)
    parts = [rng.sample(range(size), size) for _ in range(8)]
    all_values = sum(parts, [])
    return dict(zip(ORDERS, (parts[0] * 8, all_values, sorted(all_values)), strict=True))


def suite():
    data = vectors()
    cases = {}
    for task in TASKS:
        kernels = {}
        for f in FORMS:
            kernels[f] = Kernel(rule(task, f) + LOOP, f, f)
            kernels["c_" + f] = Kernel(manual(task, f), "c_" + f, f)
        for peer in PEERS:
            kernels[peer] = Kernel(
                reference(task, peer, f"4096 + (x & {mask(task)})"), peer, "field"
            )
        pairs = (
            tuple(("c_" + f, f) for f in FORMS)
            + tuple(("c_field", k) for k in PEERS)
            + (("c_field", "wide"), ("c_field", "typed"), ("wide", "field"), ("wide", "typed"))
        )
        samples = {o: (xs, [oracle(task, x, "field") for x in xs], 8192) for o, xs in data.items()}
        cases[task] = Case(kernels, samples, pairs, partial(verify, task))
    return Study(cases, SEED, 30)


if __name__ == "__main__":
    suite().cli(HERE / "native")
