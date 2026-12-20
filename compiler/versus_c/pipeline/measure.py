"""End-to-end normalization, two dependent outputs, same three-column ABI."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from trials.repair.native import invoke
from versus_c.call_range.project import ProjectCompiler
from versus_c.call_range.width import WordCompiler, NarrowCompiler
from versus_c.pipeline.inputs import HERE, SEED, TASKS, orders, outputs, pack, probes
from versus_c.pipeline.manual import manual
from versus_c.pipeline.peers import peer
from versus_c.residue.series import Study, Case

COMPILERS = {
    "base": Compiler,
    "project": ProjectCompiler,
    "word": WordCompiler,
    "narrow": NarrowCompiler,
}

BRIDGE = """
_Static_assert(sizeof(S_Record)==sizeof(size_t),"one output word per record");
_Static_assert(_Alignof(S_Record)==_Alignof(size_t),"record alignment");
void batch(size_t len, size_t *a, size_t *out) {
    size_t n=len/3;
    Array_0_usize xs={.data=a,.len=n}, ys={.data=a+n,.len=n}, zs={.data=a+2*n,.len=n};
    Array_0_Record rows={.data=(S_Record *)out,.len=n};
    Array_0_usize left={.data=out+n,.len=n}, right={.data=out+2*n,.len=n};
    size_t done=fn_run(&xs,&ys,&zs,&rows,&left,&right);
    if (done<n) out[2*n]=done;
}
"""


def source(task):
    return (HERE / (task + ".nova")).read_text()


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    def generate(self):
        if self.mode not in COMPILERS:
            return self.text
        c = COMPILERS[self.mode](self.text)
        return c.build(True) + BRIDGE


def kernels(task):
    return {
        "c": Kernel(manual(task), "c"),
        "staged": Kernel(manual(task, staged=True), "staged"),
        "cpp": Kernel(manual(task, cpp=True), "cpp"),
        **{mode: Kernel(peer(task, mode), mode) for mode in ("rust", "go", "goose")},
        **{mode: Kernel(source(task), mode) for mode in COMPILERS},
    }


def verify(task, exe, kernel, stages="both"):
    for rows in probes(task):
        out = invoke(exe, pack(rows))[0]
        want = outputs(task, rows, stages)
        if out != want:
            i = next(i for i, v in enumerate(out) if v != want[i])
            raise AssertionError((task, kernel.mode, len(rows), i, out[i], want[i]))


def samples(task, seed, reps, stages="both"):
    return {
        name: (pack(rows), outputs(task, rows, stages), reps)
        for name, rows in orders(task, seed).items()
    }


def suite():
    cases = {}
    for task in TASKS:
        apps = kernels(task)
        pairs = tuple(("c", k) for k in apps) + (
            ("base", "project"),
            ("base", "narrow"),
            ("word", "narrow"),
            ("staged", "narrow"),
        )
        cases[task] = Case(apps, samples(task, SEED, 4096), pairs, partial(verify, task))
    return Study(cases, SEED, 48)


if __name__ == "__main__":
    suite().cli(HERE / "native")
