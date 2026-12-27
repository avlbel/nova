"""Check local owners against a separate oracle on Linux x86-64."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import re
import resource
import subprocess as sp
import tempfile

import loan_exec as loan
from native_check import CC, HERE
import verify as v


def contract():
    doc = (HERE / "LOCAL_OWNER.md").read_text()
    owner, move, alias = re.findall(r"^`{3}nova\n(.*?)^`{3}$", doc, re.M | re.S)
    driver, = re.findall(r"^`{3}c\n(.*?)^`{3}$", doc, re.M | re.S)
    return owner, move, alias, driver.encode()


SCOPES = """fn silent(b:bool) {
    var a=Array<usize>()
    a.push(2)
    if b {return}
}
fn branch(b:bool)->usize {
    var v:usize=0
    if b {
        var a=Array<usize>()
        a.push(5)
        if a.len==1 { return a[0] }
    } else {
        v=2
    }
    return v
}
fn outer(n:usize)->usize {
    var i:usize=0
    var sum:usize=0
    while i<n {
        i=i+1
        if i==1 { sum=sum+1 } else {
            var a=Array<usize>()
            a.push(i)
            if i==2 { if n>1 {continue} }
            var j:usize=0
            loop {
                j=j+1
                if j==1 {continue}
                a[0]=a[0]+branch(j==2)
                if j==2 {break}
            }
            silent(i==3)
            sum=sum+a[0]
            if i==5 {break}
        }
    }
    return sum+branch(false)
}
fn run(n:usize)->usize {
    var a=Array<usize>()
    a.push(outer(n))
    if n==0 { return a.len }
    return a[0]
}
"""
SCOPES_DRIVER = b"""
int main(void) {
    const size_t want[]={1,3,3,11,20,30,30};
    for(size_t n=0;n<7;n++) {
        for(int i=0;i<3;i++) {
            if(fn_run(n)!=want[n]) return 2;
            for(size_t j=0;j<sizeof lanes_Array_0_usize/sizeof *lanes_Array_0_usize;j++){
                if(lanes_Array_0_usize[j].depth || lanes_Array_0_usize[j].top) return 3;
            }
        }
    }
    return 0;
}
"""

EFFECT = """struct Cell{n:usize}
fn effect(y:&mut Array<Cell>,d:usize)->usize{
y[0].n=y[0].n+1
return y[0].n/d
}
fn test(x:&mut Array<Cell>,y:&mut Array<Cell>)->usize{
var a=Array<usize>()
a.push(7)
a.push(effect(&mut y,x[0].n))
x[0].n=a[1]
return a[0]+a[1]
}"""


def sources(root, kits, text):
    src = root / "probe.nova"
    src.write_text(text)
    both = [sp.check_output(["bash", kit / "c11.sh", "--diagnostics=json"],
                            input=text.encode(), timeout=30) for kit in kits]
    assert both[0] == both[1]
    units = {"native": both[0]}
    for name, options in (("python", []), ("ir", ["--opt-ir"])):
        cmd = ["python3", "-S", HERE.parent / "nova01.py", "--library", "--emit-c", *options, src]
        units[name] = sp.check_output(cmd, timeout=30)
    for name, code in units.items():
        print("unit", sha256(text.encode()).hexdigest()[:16], name, sha256(code).hexdigest(), flush=True)
    return units


def flags(cc, static, san, k):
    opts = [cc, "-std=c11", "-O2", "-pedantic-errors", f"-DNOVA_CAP={k}"]
    if static:
        opts += ["-DNOVA_STATIC_STACKS"]
    if san:
        opts += [*v.SAN, "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            opts += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    return opts


def marked(app):
    data = app.read_bytes()
    assert b"__asan_" in data and b"__ubsan_" in data


def trap(site, error):
    return loan.ABORT, b"", f"{site}: Nova trap: {error}\n".encode()


def matrix(k):
    yield [], (0, b"3\n3\n", b"")
    for n, d in product(range(k+2), (0, 2)):
        if n > k:
            want = trap("2:5", "stack capacity")
        elif not d:
            want = trap("14:12", "zero divisor")
        elif n == k:
            want = trap("14:5", "stack capacity")
        else:
            want = 0, (f"{n+1}" + "".join(map(str, range(n))) + "4\n").encode()*2, b""
        yield [str(n), str(d)], want


def check(root, kits, text, driver):
    units = sources(root, kits, text)
    app = root / "app"
    counts = Counter()
    for (name, code), cc, static, san, k in product(units.items(), CC, (0, 1), (0, 1), (1, 2, 4)):
        opts = flags(cc, static, san, k)

        def build(body):
            sp.run(opts + ["-x", "c", "-", "-o", app], input=body + driver, check=True, timeout=60)
            if san:
                marked(app)

        def run(args, want, tag):
            p = sp.run([app, *args], capture_output=True, timeout=10)
            assert (p.returncode, p.stdout, p.stderr) == want, (name, opts, args, p, want)
            counts[tag] += 1

        build(code)
        if text == SCOPES:
            run([], (0, b"", b""), "scopes")
            continue
        for args, want in matrix(k):
            run(args, want, want[2].decode().strip() or "ok")
        if k == 1 and not static:
            site = b"backing = mmap("
            assert code.count(site) == 1
            build(code.replace(site, b"#define mmap(...) MAP_FAILED\n    " + site))
            for args, pos in (([], "27:9"), (["0", "2"], "8:5")):
                run(args, trap(pos, "stack reservation failed"), "failed mmap")
        if name == "native" and k == 1:
            stmt = b"leave_frame(&owner.frame);"
            assert stmt in code
            build(code.replace(stmt, b"(void)0;", 1))
            run(["0", "2"], (3, b"", b""), "lost release")
    print("verified", dict(sorted(counts.items())), flush=True)


def expected(k, nx, ny, x, y):
    def fail(site, why):
        return *trap(site, why), loan.cells(x, y)

    if not nx:
        return fail("9:22", "index out of range")
    if not ny:
        return fail("3:8", "index out of range")
    if y == loan.LIMIT:
        return fail("3:8", "overflow")
    y += 1
    if not x:
        return fail("4:8", "zero divisor")
    if k < 2:
        return fail("9:1", "stack capacity")
    x = y // x
    if x > loan.LIMIT - 7:
        return fail("11:8", "overflow")
    return 0, f"{x+7}\n".encode(), b"", loan.cells(x, y)


def effects(root, state, kits):
    units = sources(root, kits, EFFECT)
    samples = list(product(range(3), range(3), loan.VALUES, loan.VALUES))
    for k in (1, 2):
        baseline = None
        for (name, code), cc, static, san in product(units.items(), CC, (0, 1), (0, 1)):
            opts = flags(cc, static, san, k)
            sample = (1, 1, 0, 7)
            lost = loan.compile_one(root, opts + ["-DLOSE_WRITE"], code)
            actual = loan.invoke(lost, state, *sample)
            want = expected(k, *sample)
            assert actual[:3] == want[:3] and actual[3] != want[3]
            exe = loan.compile_one(root, opts, code)
            if san:
                marked(exe)
            counts, digest = Counter(), sha256()
            for sample in samples:
                result = loan.invoke(exe, state, *sample)
                assert result == expected(k, *sample), (name, opts, sample, result, expected(k, *sample))
                status, out, err, memory = result
                counts[err.decode().strip() or "ok"] += 1
                digest.update(bytes([status % 256]) + out + err + memory)
            summary = dict(sorted(counts.items())), digest.hexdigest()
            assert baseline is None or baseline == summary
            baseline = summary
            print("effects", k, name, cc, static, san, counts.total(), digest.hexdigest(), flush=True)
        print("per build", k, *baseline, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=2)
    args = opt.parse_args()
    kits = [p.resolve() for p in args.kits]
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as state:
        root = Path(work)
        owner, _, _, driver = contract()
        check(root, kits, owner, driver)
        check(root, kits, SCOPES, SCOPES_DRIVER)
        effects(root, state, kits)
