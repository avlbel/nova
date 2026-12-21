"""Paired guarded scans and object cost on the input family from READ.md."""

from functools import partial
import runtime
import read_kernels as rk
import read_time
from versus_c.llvm01 import accumulate

CHOICES = ("llvm", "guard")
TASKS = {
    "count": rk.BODY["count"],
    "sum": rk.BODY["sum"],
    "charged": "if x % 11 == 0 { total = total + x % 251; }",
    "seeded": "total = total + x % 199;",
}
REPS = {**rk.REPS, "charged": rk.REPS["count"], "seeded": rk.REPS["sum"]}


def code(task, mode):
    text = rk.render(task, mode, TASKS[task])
    if task == "seeded":
        for decl in ("total", "total: usize", "total: u64"):
            text = text.replace(decl + " = 0", decl + " = 7")
    return text


def model(task, xs):
    if task == "charged":
        return sum(divmod(x, 251)[1] for x in xs if divmod(x, 11)[1] == 0)
    if task == "seeded":
        return 7 + sum(divmod(x, 199)[1] for x in xs)
    return rk.oracle(task, xs)


class Kernel(rk.Kernel):
    @property
    def backend(self):
        return "llvm" if self.mode == "guard" else super().backend

    def generate(self):
        if self.mode == "guard":
            return accumulate.lower(self.text)
        return super().generate()


def study():
    return read_time.Reads(
        {
            t: rk.workload(
                t,
                modes=rk.MODES + ("guard",),
                maker=Kernel,
                code=code,
                model=model,
                repeats=REPS,
            )
            for t in TASKS
        },
        201303,
        rk.ROUNDS,
        rk.DRIVER,
    )


if __name__ == "__main__":
    runtime.cli(
        study(),
        runtime.HERE / "acc",
        partial(read_time.report, candidates=dict.fromkeys(TASKS, CHOICES)),
    )
