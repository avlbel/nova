"""Check both orders of a B4 counter reset, including stores visible after abort."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import re
import resource
import subprocess as sp
import tempfile

import driver_check as dc
import loan_exec as loan
from native_check import CC, HERE, check
import owner_exec

MAX = loan.LIMIT
VALUES = (0, 1, 7, 8, 9, MAX // 2, MAX - 1, MAX)
QUICK = (
    (0, 0, MAX, MAX), (1, 0, MAX, 0), (2, 0, 1, MAX),
    (2, 1, MAX, MAX), (1, 1, MAX, 0), (1, 1, MAX, 8), (1, 1, MAX, 9),
    (2, 1, MAX, 8), (2, 1, MAX, 9), (2, 1, MAX - 1, 8),
    (2, 2, 0, 8), (2, 1, 0, 9),
)
SITES = {"direct": "9:7", "mirror": "11:7"}
SOURCE = """struct Cell{n:usize}
fn effect(y:&mut Array<Cell>)->bool{
y[0].n=y[0].n+1
return 8/(y[0].n-1)>0
}
fn test(x:&mut Array<Cell>,y:&mut Array<Cell>)->usize{
var total=x[0].n
BRANCH
x[0].n=total
x[1].n=total
return total
}"""
BRANCH = {
    "direct": """if total!=1 && effect(&mut y) {
total=total+1
} else {
total=0
}""",
    "mirror": """if total==1 || !effect(&mut y) {
total=0
} else {
total=total+1
}""",
}
# Require the completed bool twice, the same local and a checked addition.
STEP = re.compile(
    rb"""^(v\d+)=nv_unsigned\((t\d+)\?(\1:0|0:\1),'\+',(!?)\2,"(\d+:\d+)"\);$""", re.M
)


def expected(site, nx, ny, x, y):
    def fail(where, why):
        return *owner_exec.trap(where, why), loan.cells(x, y)

    if not nx:
        return fail("7:11", "index out of range")
    if x == 1:
        x = 0  # Short circuit. Even y with length zero is legal here.
    else:
        if not ny:
            return fail("3:8", "index out of range")
        if y == MAX:
            return fail("3:8", "overflow")
        y += 1
        if y == 1:
            return fail("4:8", "zero divisor")
        if y > 9:
            x = 0
        elif x == MAX:
            return fail(site, "overflow")
        else:
            x += 1
    # The first store has already happened when the second index fails.
    if nx == 1:
        return fail("14:1", "index out of range")
    return 0, f"{x}\n".encode(), b"", loan.CELLS.pack(81, x, x, 83, y, 84, 85)


def accepted(cmd, raw):
    p = sp.run(cmd, input=raw, capture_output=True, timeout=30)
    assert (p.returncode, p.stderr) == (0, b"") and p.stdout, (cmd, p.returncode, p.stderr)
    return p.stdout


def sources(root, kits, direction):
    raw = SOURCE.replace("BRANCH", BRANCH[direction]).encode()
    src = root / "probe.nova"
    src.write_bytes(raw)
    print("source", direction, sha256(raw).hexdigest())
    units = {}
    for name, kit in zip(("counter", "reset-gcc", "reset-clang"), kits, strict=True):
        status, body, err = dc.invoke(kit / "emit", raw, dc.FLAG)
        assert check(kit / "check", raw) == (status, err) == (0, b""), (name, err)
        units[name] = accepted(["bash", kit / "c11.sh", dc.FLAG], raw)
        assert units[name] == (kit / "prefix.h").read_bytes() + body
    for name, opts in (("python", []), ("ir", ["--opt-ir"])):
        cmd = ["python3", "-BS", HERE.parent / "nova01.py", "--library", "--emit-c", *opts, src]
        units[name] = accepted(cmd, b"")
    for name, code in units.items():
        print("unit", direction, name, sha256(code).hexdigest(), flush=True)
    assert units["reset-gcc"] == units["reset-clang"]
    assert not STEP.search(units["counter"])
    (var, _, base, negation, pos), = STEP.findall(units["reset-gcc"])
    assert pos.decode() == SITES[direction]
    operands = (var + b":0", b"") if direction == "direct" else (b"0:" + var, b"!")
    assert (base, negation) == operands
    return units


def build(root, flags, code, san):
    exe = loan.compile_one(root, flags, code)
    if san:
        owner_exec.marked(exe)
    return exe


def controls(root, state, flags, san, code, site):
    # All three mutants must fail in the predicted way, even with sanitizers.
    sample = (1, 1, MAX, 8)
    want = expected(site, *sample)
    assert want == (*owner_exec.trap(site, "overflow"), loan.cells(MAX, 9))
    lost = build(root, flags + ["-DLOSE_WRITE"], code, san)
    assert loan.invoke(lost, state, *sample) == (*want[:3], loan.cells(MAX, 8))

    # Wrapped addition hides the first failure and allows a visible x[0] store.
    unchecked = STEP.sub(rb"""\1=(\2?\3)+\4\2;""", code)
    exe = build(root, flags, unchecked, san)
    actual = loan.invoke(exe, state, *sample)
    assert actual == (*owner_exec.trap("14:1", "index out of range"), loan.cells(0, 9)), actual

    # An increment performed on the reset path causes a false overflow.
    eager = STEP.sub(rb"""\1=nv_unsigned(\1,'+',1,"\5");""", code)
    exe = build(root, flags, eager, san)
    sample = (2, 1, MAX, 9)
    assert expected(site, *sample) == (0, b"0\n", b"", loan.CELLS.pack(81, 0, 0, 83, 10, 84, 85))
    actual = loan.invoke(exe, state, *sample)
    assert actual == (*owner_exec.trap(site, "overflow"), loan.cells(MAX, 10)), actual


def audit(root, state, kits, quick):
    samples = QUICK if quick else tuple(product(range(3), range(3), VALUES, VALUES))
    runs = 0
    for direction, site in SITES.items():
        units = sources(root, kits, direction)
        cases = [(sample, expected(site, *sample)) for sample in samples]
        counts = Counter(want[2].decode().strip() or "ok" for _, want in cases)
        changed = sum(want[0] != 0 and want[3] != loan.cells(*s[2:]) for s, want in cases)
        print("per build", direction, dict(sorted(counts.items())), "changed on trap", changed)
        for cc, san in product(CC, (0, 1)):
            flags = owner_exec.flags(cc, 0, san, 2)
            for name, code in units.items():
                exe = build(root, flags, code, san)
                digest = sha256()
                for sample, want in cases:
                    result = loan.invoke(exe, state, *sample)
                    assert result == want, (direction, cc, san, name, sample, want, result)
                    status, out, err, memory = result
                    digest.update(bytes([status % 256]) + out + err + memory)
                    runs += 1
                print(direction, name, cc, san, len(cases), digest.hexdigest(), flush=True)
            controls(root, state, flags, san, units["reset-gcc"], site)
            print("controls", direction, cc, san, "lost write, wrapped add, false overflow",
                  flush=True)
    print("verified", runs, "runs excluding controls")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("counter", type=Path)
    opt.add_argument("reset_gcc", type=Path)
    opt.add_argument("reset_clang", type=Path)
    opt.add_argument("--quick", action="store_true", help="12 directed inputs per build")
    args = opt.parse_args()
    kits = [p.resolve() for p in (args.counter, args.reset_gcc, args.reset_clang)]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile(buffering=0) as state:
        audit(Path(work), state, kits, args.quick)
