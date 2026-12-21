"""Amortization of one precomputed reciprocal on each whole-array call."""

from functools import partial
import runtime
import read_kernels as rk
import read_time
from versus_c.llvm01 import divisor

CHOICES = ("llvm", "prepared")
TASKS = {
    "gather": rk.BODY["gather"],
    "residue": "let y = x % n;\n        if y > total { total = y; }",
    "double": "let y = xs[x % n];\n        let z = xs[y % n];\n        if z > total { total = z; }",
}
REPS = {
    t: tuple(r // (2 if t == "double" else 1) for r in rk.REPS["gather"]) for t in TASKS
}


def code(task, mode):
    text = rk.render("gather", mode, TASKS[task])
    if mode in ("c", "cpp"):
        text = text.replace("let z", "size_t z").replace(
            "if z > total", "if (z > total)"
        )
    if mode == "goose":
        text = text.replace("xs[y % n]", "xs[(y % (n as u64)) as i64]").replace(
            "x % n;", "x % (n as u64);"
        )
    return text


def model(task, xs):
    n = len(xs)
    depth = {"residue": 0, "gather": 1, "double": 2}[task]

    def get(x):
        if not depth:
            return divmod(x, n)[1]
        for _ in range(depth):
            x = xs[divmod(x, n)[1]]
        return x

    return max(map(get, xs), default=0)


class Kernel(rk.Kernel):
    @property
    def backend(self):
        return "llvm" if self.mode == "prepared" else super().backend

    def generate(self):
        if self.mode == "prepared":
            return divisor.lower(self.text)
        return super().generate()


def study():
    modes = tuple(m for m in rk.MODES if m != "checked") + ("prepared",)
    return read_time.Reads(
        {
            t: rk.workload(
                t, modes=modes, maker=Kernel, code=code, model=model, repeats=REPS
            )
            for t in TASKS
        },
        201306,
        rk.ROUNDS,
        rk.DRIVER,
    )


if __name__ == "__main__":
    runtime.cli(
        study(),
        runtime.HERE / "div",
        partial(read_time.report, candidates=dict.fromkeys(TASKS, CHOICES)),
    )
