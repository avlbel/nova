"""Study the unchanged compiler on four unseen modules and five call shapes."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from trials.repair.native import invoke
from versus_c.pipeline.once import Once
from versus_c.records.domain import (
    HERE,
    CALLS,
    SIZES,
    orders,
    reference,
    pack,
    probes,
    width,
    source,
)
from versus_c.records.manual import manual
from versus_c.records.peers import peer
from versus_c.residue.series import Study, Case

SEED = 201221
COMPILERS = {"base": Compiler, "once": Once}
PEERS = ("cpp", "rust", "go", "goose")


def bridge(case):
    cols = width(case)
    size = cols - 2
    tail = (
        "if(n){ --xs.len; rows.data[n-1]=(S_Record){.f_address=a[3*n-1]}; }"
        if case == "partial"
        else ""
    )
    extra = "Array_0_usize ws={.data=a+3*n,.len=n};" if cols == 4 else ""
    fourth = "&ws," if cols == 4 else ""
    return f"""
_Static_assert(sizeof(S_Record)=={size}*sizeof(size_t),"record size");
_Static_assert(_Alignof(S_Record)==_Alignof(size_t),"record alignment");
void batch(size_t len, size_t *restrict a, size_t *restrict out) {{
    size_t n=len/{cols};
    Array_0_usize xs={{.data=a,.len=n}}, ys={{.data=a+n,.len=n}}, zs={{.data=a+2*n,.len=n}};
    {extra}
    Array_0_Record rows={{.data=(S_Record *)out,.len=n}};
    Array_0_usize left={{.data=out+{size}*n,.len=n}}, right={{.data=out+{size + 1}*n,.len=n}};
    {tail}
    if(fn_run(&xs,&ys,&zs,{fourth}&rows,&left,&right)!=n) abort();
}}
"""


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str
    case: str
    cls: type = None

    def generate(self):
        if self.cls is None:
            return self.text
        return self.cls(self.text).build(True) + bridge(self.case)


def verify(case, changed, exe, kernel):
    for rows in probes(case):
        got = invoke(exe, pack(rows))[0]
        want = reference(case, rows, changed)
        if got != want:
            i = next(i for i, v in enumerate(got) if v != want[i])
            raise AssertionError((case, changed, kernel.mode, len(rows), i, got[i], want[i]))


def samples(case, changed, seed, sizes=SIZES):
    result = {}
    for n, reps in sizes.items():
        for key, rows in orders(case, n, seed).items():
            result[f"{n}-{key}"] = pack(rows), reference(case, rows, changed), reps
    return result


def kernels(case, changed, modes, peers):
    result = {"c": Kernel(manual(case, changed), "c", case)}
    for mode in peers:
        text = manual(case, changed, cpp=True) if mode == "cpp" else peer(case, mode, changed)
        result[mode] = Kernel(text, mode, case)
    for name, cls in modes.items():
        result[name] = Kernel(source(case, changed), name, case, cls)
    return result


def suite():
    cases = {}
    for case in CALLS:
        apps = kernels(case, False, COMPILERS, PEERS)
        pairs = tuple(("c", k) for k in apps) + (("base", "once"),)
        cases[case] = Case(apps, samples(case, False, SEED), pairs, partial(verify, case, False))
    return Study(cases, SEED, 32)


if __name__ == "__main__":
    suite().cli(HERE / "native")
