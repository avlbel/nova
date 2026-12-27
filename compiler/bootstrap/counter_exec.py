"""Checked conditional increments with side effects, skipped calls and competing traps."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import resource
import subprocess as sp
import tempfile

import loan_exec as loan
from native_check import CC
import owner_exec
from counter_replay import BLOCK, REPLACEMENT

SOURCE = """struct Cell{n:usize}
fn effect(y:&mut Array<Cell>)->bool{
y[0].n=y[0].n+1
return 8/(y[0].n-1)>0
}
fn test(x:&mut Array<Cell>,y:&mut Array<Cell>)->usize{
var total=x[0].n
if total!=0 && effect(&mut y) {
total=total+1
}
x[0].n=total
return total
}"""


def expected(nx, ny, x, y):
    def fail(site, why):
        return *owner_exec.trap(site, why), loan.cells(x, y)

    if not nx:
        return fail("7:11", "index out of range")
    if x:
        if not ny:
            return fail("3:8", "index out of range")
        if y == loan.LIMIT:
            return fail("3:8", "overflow")
        y += 1
        if y == 1:
            return fail("4:8", "zero divisor")
        if y <= 9:
            if x == loan.LIMIT:
                return fail("9:7", "overflow")
            x += 1
    return 0, f"{x}\n".encode(), b"", loan.cells(x, y)


def audit(root, state, old, kits):
    units = owner_exec.sources(root, kits, SOURCE)
    units["owner"] = sp.check_output(["bash", old / "c11.sh", "--diagnostics=json"],
                                     input=SOURCE.encode(), timeout=30)
    assert BLOCK.subn(REPLACEMENT, units["owner"]) == (units["native"], 1)
    values = (0, 1, 7, 8, 9, loan.LIMIT // 2, loan.LIMIT - 1, loan.LIMIT)
    baseline = None
    for cc, san in product(CC, (0, 1)):
        flags = owner_exec.flags(cc, 0, san, 2)
        for name, code in units.items():
            exe = loan.compile_one(root, flags, code)
            if san:
                owner_exec.marked(exe)
            counts, digest = Counter(), sha256()
            for sample in product(range(3), range(3), values, values):
                result = loan.invoke(exe, state, *sample)
                assert result == expected(*sample), (cc, name, sample, result, expected(*sample))
                status, out, err, memory = result
                counts[err.decode().strip() or "ok"] += 1
                digest.update(bytes([status % 256]) + out + err + memory)
            summary = dict(sorted(counts.items())), digest.hexdigest()
            assert baseline is None or baseline == summary
            baseline = summary
            print(name, cc, san, counts.total(), digest.hexdigest(), flush=True)
        lost = loan.compile_one(root, flags + ["-DLOSE_WRITE"], units["native"])
        args = (1, 1, loan.LIMIT, 7)
        observed = loan.invoke(lost, state, *args)
        wanted = expected(*args)
        assert observed[:3] == wanted[:3] and observed[3] != wanted[3]
        # An unconditional increment traps on the maximum even when effect returns false.
        mutant, n = BLOCK.subn(rb"""\3=nv_unsigned(\3,'+',1,\6);\n""", units["owner"])
        assert n == 1
        exe = loan.compile_one(root, flags, mutant)
        sample = (1, 1, loan.LIMIT, 9)
        assert expected(*sample)[0] == 0
        assert loan.invoke(exe, state, *sample)[:3] == owner_exec.trap("9:7", "overflow")
        print("controls", cc, san, "lost write and false overflow")
    print("per build", *baseline)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("old", type=Path)
    opt.add_argument("kits", type=Path, nargs=2)
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as state:
        audit(Path(work), state, args.old.resolve(), [p.resolve() for p in args.kits])
