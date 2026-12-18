"""Instrument only a diagnostic copy. stderr preserves the prefix even on abort."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile

from impact.guards.study import INPUTS
from impact.returns.effects import MAX, Trap
from impact.returns.native import run, check
from impact.reuse.plan import analyze, replay
from nova01 import Compiler
from trials.tasks import render


def recorded(text, inputs):
    code = Compiler(text).build(library=True)
    header = "size_t fn_core(size_t v_x) {"
    assert code.count(header) == 1
    hook = r' fprintf(stderr, "@%zu\n", v_x);'
    code = "#include <stdio.h>\n" + code.replace(header, header+hook)
    driver = r"""
_Static_assert(sizeof(size_t) == 8, "expected 64-bit usize");
int main(void) {
    size_t x;
    while (scanf("%zu", &x) == 1) {
        size_t y = fn_output(x);
        fprintf(stderr, "#\n");
        printf("%zu\n", y);
    }
    return 0;
}
"""
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"run"
        subprocess.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
                       input=code+driver, cwd=tmp, text=True, timeout=15, check=True)
        return subprocess.run([exe], cwd=tmp, input="".join(f"{x}\n" for x in inputs),
                              capture_output=True, timeout=10, text=True)


def events(args):
    return "".join(f"@{a}\n" for a in args)


def verify_trace(text, reference, program):
    p = recorded(text, INPUTS)
    stdout, stderr, count = [], [], 0
    for x in INPUTS:
        _, value, args = reference(x)
        if program:
            answers = {a: reference(a)[0] for a in args}
            assert replay(program, x, answers)[:2] == (value, args), x
        stdout.append(f"{value}\n")
        stderr.append(events(args)+"#\n")
        count += len(args)
    assert p.returncode == 0 and p.stdout == "".join(stdout) and p.stderr == "".join(stderr)
    return dict(inputs=len(INPUTS), calls=count, sha256=sha256(p.stderr.encode()).hexdigest(),
                first=reference(0)[2], last=reference(MAX)[2])


def traps():
    zero = lambda site: Trap("zero divisor", site)
    high = Trap("overflow", "6:8")
    first = "let v = core(x)\n"
    add = first+"return v + core(x / 2)"
    # For each revision specify the independent answers actually required, outcome and trace.
    cases = {
        "before": ("return 9 / x + core(x) + core(x / 2)", 0,
                   ("return 9 / x", {}, zero("5:8"), ()), ("return x", {}, zero("5:8"), ())),
        "first": (add, 0,
                  ("return 9 / x", {0: zero("2:8")}, zero("2:8"), (0,)),
                  ("return x", {0: 0}, 0, (0, 0))),
        "between": (first+"return 9 / v + core(x / 2)", 1,
                    ("return 0 / x", {1: 0}, zero("6:8"), (1,)),
                    ("return 1 / x", {1: 1, 0: zero("2:8")}, zero("2:8"), (1, 0))),
        "after": (add, MAX,
                  ("return x", {MAX: MAX, MAX//2: MAX//2}, high, (MAX, MAX//2)),
                  ("return x % 8", {MAX: 7, MAX//2: 7}, 14, (MAX, MAX//2))),
        "same": (first+"return v + core(x)", MAX,
                 ("return x", {MAX: MAX}, high, (MAX, MAX)),
                 ("return 1", {MAX: 1}, 2, (MAX, MAX))),
        "once": (first+"return v + v", MAX,
                 ("return x", {MAX: MAX}, high, (MAX,)),
                 ("return 1", {MAX: 1}, 2, (MAX,))),
        "moved": (first+"return v / v", 0,
                  ("return x", {0: 0}, zero("6:8"), (0,)),
                  ("\nreturn x", {0: 0}, zero("7:8"), (0,))),
    }
    results = {}
    for name, (body, x, old, new) in cases.items():
        src = [render(dict(core=case[0], output=body)) for case in (old, new)]
        plan = analyze(*src, "output", "core")
        assert not plan.reason, (name, plan.reason)
        results[name] = []
        for s, program, (_, answers, value, args) in zip(src, (plan.before, plan.after), (old, new)):
            actual = run(s, "core", list(answers), single=True) if answers else {}
            target = {str(a): check(actual[a], v) for a, v in answers.items()}
            out, trace, steps = replay(program, x, answers)
            assert (out, trace) == (value, args), name
            expected = check(run(s, "output", [x], single=True)[x], value)
            p = recorded(s, [x])
            assert p.returncode == expected[0] and p.stdout == expected[1]
            assert p.stderr == events(args) + ("#\n" if not p.returncode else "") + expected[2]
            results[name].append(dict(x=x, target=target, output=expected, calls=args, steps=steps))
    return results
