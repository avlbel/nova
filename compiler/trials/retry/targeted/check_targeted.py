"""One functional probe, no timings. Exercise the unchanged export from a separate C caller."""
from array import array
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from targeted import choose
from compiler01 import Compiler
from native_loop import inputs, module, steps, wrapper
from truth import wallet


def prepare(text):
    c = Compiler(text, opt_ranges=True)
    return c, c.build(library=True)


def control(raw, task):
    text = module(task, raw)
    c, stock = prepare(text)
    for opts in (dict(limit=1), dict(depth=1), dict(budget=1)):
        assert choose(c, stock, task, **opts) == (stock, {})
    for bad in ("missing", "apply_event"):
        assert choose(c, stock, bad) == (stock, {})
    # The same transition a second time must cause fallback, not two redirections.
    line = "        state = apply_event(state, op, amount)"
    head, tail = text.rsplit(line, 1)
    twice, original = prepare(head + line + "\n" + line + tail)
    assert choose(twice, original, task) == (original, {})
    other, original = prepare(text.replace("fn "+task+"(", "fn renamed("))
    assert set(choose(other, original, "renamed")[1]) == {"renamed"}
    tuned, plan = choose(c, stock, task)
    assert set(plan) == {task} and set(plan[task]) == {"apply_event"}
    assert c.done[task] not in tuned
    assert all(tuned.count(body) == 1 for k, body in c.done.items() if k != task)
    # The only change within the selected original definition is its single call.
    expected = c.done[task].replace("fn_apply_event(", "nv_transfer_apply_event(")
    assert tuned.count(expected) == 1
    print(task, plan, len(stock), len(tuned))
    return tuned + "\n" + wrapper(task, True), set(c.done)


MAIN = """
#include <stdio.h>
#include <stddef.h>
size_t fn_simulate(size_t, size_t, size_t);
void trial(size_t, size_t, const size_t *, size_t *);
int main(void) {
    const size_t seeds[] = {0, 1, 1000, 1001, 2147483646};
    for (size_t i=0; i<5; ++i) {
        size_t seed = seeds[i], ops[128] = {seed};
        for (size_t n=0; n<=64; ++n) {
            size_t result[42];
            trial(seed % 1001, n, ops, result);
            for (size_t j=0; j<18; ++j) result[23+j] = fn_simulate(seed,n,j);
            result[41] = fn_simulate(seed,n,99);
            if (fwrite(result, sizeof(size_t), 42, stdout) != 42) return 1;
        }
    }
}
"""


def old_steps(seed, count):
    for _ in range(count):
        seed = (48271*seed + 1) % 2147483647
        yield seed % 8, (seed//8) % 501


def verify(unit, names):
    expected = array("Q")
    for seed in (0, 1, 1000, 1001, 2147483646):
        for count in range(65):
            expected.extend(wallet(seed%1001, steps(seed,count), 0))
            expected.extend(wallet(seed%1001, old_steps(seed,count), 0)[:18])
            expected.append(1)
    with TemporaryDirectory() as work:
        root = Path(work)
        (root/"library.c").write_text(unit)
        (root/"main.c").write_text(MAIN)
        sp.run(["gcc","-std=c11","-O1","-c","library.c"], cwd=root, check=True)
        nm = sp.check_output(["nm","-g","--defined-only","library.o"], cwd=root, text=True)
        exports = {row.split()[-1] for row in nm.splitlines() if " T " in row}
        assert exports == {"trial"} | {"fn_" + k for k in names}
        sp.run(["gcc","-std=c11","main.c","library.o","-o","run"], cwd=root, check=True)
        reply = sp.run(["./run"], cwd=root, capture_output=True, check=True)
        assert not reply.stderr and reply.stdout == expected.tobytes()
        print("exports", len(exports), "cases", len(expected)//42, "words", len(expected))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    raw = inputs()[0]
    control(raw, "batch")
    verify(*control(raw, "generate"))
