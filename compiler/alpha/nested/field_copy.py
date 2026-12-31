"""Additional A15.1 cases for copying, order of effects and overlap."""
import json
from pathlib import Path
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from projections import PREFIX, checked, build, result, run, digest


def module(field):
    return PREFIX.replace(" n:", f" {field}:") + """fn take(p: Pair) -> usize {
    var q = p
    let old = q.a.n
    q.a = q.b
    return old + q.a.n
}
fn f(p: Pair,xs: &mut Array<usize>,ys: &Array<usize>) { xs[p.a.n] = ys[p.b.n] }
fn add(xs: &mut Array<usize>, n: usize) { xs.push(n) }
fn send(xs: &mut Array<usize>, p: Pair) { add(&mut xs, p.a.n) }
""".replace(".n", "."+field)


PROBE = b"""
int main(int argc, char **argv) {
    (void)argv;
    size_t a[3] = {0, 0, 0}, b[2] = {7, 42};
    NStack sa = {.data=a, .capacity=3}, sb = {.data=b, .capacity=2};
    Array_0_usize xs = {enter_frame(&sa), 2, a}, ys = {enter_frame(&sb), 2, b};
    resize_frame(xs.frame, 2, "input");
    resize_frame(ys.frame, 2, "input");
    S_Pair pair = {{0,false},{1,true}};
    if (fn_take(pair) != 1) return 1;
    fn_f(pair, &xs, &ys);
    if (a[0]!=42 || a[1]!=0 || b[1]!=42 || xs.len!=2) return 2;
    S_Pair next = {{5,true},{71,false}};
    if (fn_take(next) != 76) return 3;
    fn_send(&xs, next);
    if (xs.len!=3 || a[2]!=5) return 4;
    if (argc>1) {
        next.f_b = argc==2 ? pair.f_b : next.f_b;
        fn_f(next, &xs, &ys);
        return 5;
    }
    leave_frame(&xs.frame);
    leave_frame(&ys.frame);
    return 0;
}
"""


def verify(root, cli, kits):
    path = root/"unit.nova"
    exe = root/"probe"
    for field in ("n", "len", "byte_len"):
        raw = module(field).encode()
        path.write_bytes(raw)
        plain = run([cli, "--library", "--emit-c", path])
        error, code = checked(kits[0], raw)
        assert not error and checked(kits[1], raw) == (None, code)
        changed = raw.replace(b"add(&mut xs, p.a."+field.encode()+b")",
                              b"add(&mut xs, xs[p.a."+field.encode()+b"])")
        assert changed != raw
        path.write_bytes(changed)
        p = sp.run([cli, "--library", "--check", "--diagnostics=json", path],
                   capture_output=True, timeout=30)
        assert not p.stdout and p.returncode == 1
        note = json.loads(p.stderr)
        denial, output = checked(kits[0], changed)
        assert denial and not output and checked(kits[1], changed) == (denial, b"")
        assert note["code"] == "E_BORROW" and denial["reason"] == "overlap"
        assert note["pos"] == denial["pos"]
        print(field, digest(raw), digest(code), note["code"], denial["reason"], note["pos"], flush=True)
        for tag, unit in (("A3", plain), ("chain", code)):
            for cc in ("gcc", "clang"):
                for san in (False, True):
                    build(exe, unit+PROBE, cc, san)
                    result(exe, [])
                    for times, pos in [(1, 57), (2, 68+len(field))]:
                        result(exe, ["error"]*times, -signal.SIGABRT,
                               stderr=f"11:{pos}: Nova trap: index out of range\n".encode())
                    print(field, tag, cc, int(san), 3, flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("python3 -BS field_copy.py NOVA CHAIN_GCC CHAIN_CLANG")
    cli, *kits = (Path(s).absolute() for s in sys.argv[1:])
    with TemporaryDirectory() as work:
        verify(Path(work), cli, kits)
