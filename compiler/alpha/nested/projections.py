"""A15.1. Compare admissions, the precise internal field and actual reads."""
import json
from pathlib import Path
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from audit import checked, expanded
from exercise import ROOT, LAB, build, digest, result, run

PREFIX = """struct Field { n: usize
active: bool }
struct Pair { a: Field
b: Field }
"""
GOOD = """fn plus(p: Pair) -> usize { return p.a.n + p.b.n }
fn read(p: Pair, xs: &Array<usize>) -> bool {
    return p.a.active && xs[p.a.n] == p.b.n
}
fn consume(p: Pair, xs: &mut Array<usize>) {
    xs.push(p.b.n)
    xs[p.a.n] = p.b.n
}
fn select(p: Pair) -> usize {
    let copy = p
    if copy.b.active { return copy.b.n }
    return p.a.n
}
"""
PROBE = b"""
int main(int argc, char **argv) {
    (void)argv;
    size_t v[3] = {15, 20, 0};
    NStack stack = {.data=v,.capacity=3};
    Array_0_usize xs = {enter_frame(&stack), 2, v};
    resize_frame(xs.frame, 2, "input");
    S_Pair pair = {{0,true},{15,false}};
    if (!fn_read(pair,&xs) || fn_plus(pair)!=15 || fn_select(pair)!=0) return 1;
    pair.f_b.f_active = true;
    pair.f_a.f_n = 1;
    if (fn_read(pair,&xs) || fn_select(pair)!=15 || fn_plus(pair)!=16) return 2;
    fn_consume(pair,&xs);
    if (xs.len!=3 || stack.top!=3 || v[2]!=15 || v[1]!=15 || v[0]!=15) return 3;
    pair.f_a.f_n = SIZE_MAX;
    pair.f_a.f_active = argc==2;
    if (fn_read(pair,&xs)) return 4;
    if (argc==3) return (int)fn_plus(pair);
    leave_frame(&xs.frame);
    return 0;
}
"""


def extra():
    for label, src in [
        ("compute", GOOD),
        ("local", "fn f(p: Pair) -> usize { let n = p.a.n\nreturn n }"),
        ("assign", "fn f(p: Pair) -> usize { var n: usize = 0\nn = p.a.n\nreturn n }"),
        ("constructor", "fn f(p: Pair) -> Field { return Field { n: p.a.n, active: p.b.active } }"),
        ("condition", "fn f(p: Pair) -> bool { return !p.a.active || p.b.active }"),
        ("call", "fn keep(n: usize) -> usize { return n }\nfn f(p: Pair) -> usize { return keep(p.b.n) }"),
        ("different", "fn f(p: Pair) -> bool { return p.a.n != p.b.n }"),
        ("while", "fn f(p: Pair) -> usize { var i: usize = 0\nwhile i < p.b.n { i = i + 1 }\nreturn i }"),
    ]:
        yield label, src, "ok", None
    for s, why, field in [
        ("p.unknown.n", "unknown_field", "unknown"),
        ("p.a.bad", "unknown_field", "bad"),
        ("p.bad.n", "unknown_field", "bad"),
        ("p.first.second", "unknown_field", "first"),
        ("(p.bad).also_bad", "unknown_field", "bad"),
        ("(p.a).bad", "unknown_field", "bad"),
        ("(missing.a).bad", "unknown_variable", None),
        ("p.a.a", "unknown_field", "a"),
        ("p.b.len", "unknown_field", "len"),
        ("p.a.active", "type_mismatch", None),
        ("unknown.a.n", "unknown_variable", None),
        ("absent.first.second", "unknown_variable", None),
        ("p.a.n.deep", "body", None),
    ]:
        yield s, f"fn f(p: Pair) -> usize {{ return {s} }}", why, field
    for label, src in [
        ("write", "fn f(p: Pair) -> Pair { var q = p\nq.a.n = 1\nreturn q }"),
        ("indexed", "fn f(xs: &Array<Pair>) -> usize { return xs[0].a.n }"),
        ("temporary", "fn g(p: Pair) -> Pair { return p }\nfn f(p: Pair) -> usize { return g(p).a.n }"),
        ("index-write", "fn f(xs: &mut Array<Pair>) { xs[0].b.n = 0 }"),
    ]:
        yield label, src, "body", None


def build_probe(root, kit):
    # Expose Projection.detail after the real check without modifying the kit.
    base = LAB.parent / "bootstrap"
    src = run(["bash", kit/"c11.sh"], input=(kit/"check.nova").read_bytes())
    (root/"lexer.c").write_bytes(src)
    driver = (base/"native_check_driver.c").read_text()
    anchor = "    RELEASE(info);"
    assert driver.count(anchor) == 1
    driver = driver.replace(anchor, """
    for (size_t i = 0; i < answers.len; ++i) {
        S_Projection p = answers.data[i];
        if (p.f_kind < 2) continue;
        if (p.f_kind == 3) {
            assert(p.f_detail < tokens.len);
            S_Token selected = tokens.data[p.f_detail];
            printf("%zu %zu\\n", selected.f_start, selected.f_end);
        }
        break;
    }
""" + anchor)
    (root/"observe.c").write_text(driver)
    (root/"probe_arrays.h").write_bytes((base/"probe_arrays.h").read_bytes())
    exe = root/"detail"
    run(["gcc", "-std=c11", "-O2", "-pedantic-errors", "-I", root, "-I", base,
         root/"observe.c", "-o", exe])
    return exe


def application(cli, kits, src, root):
    path = root/"module.nova"
    assert path.read_bytes() == src
    plain = run([cli, "--library", "--emit-c", path])
    code = checked(kits[0], src)[1]
    exe = root/"app"
    for unit in (plain, code):
        for cc in ("gcc", "clang"):
            for san in (False, True):
                build(exe, unit+PROBE, cc, san)
                result(exe, [])
                result(exe, ["error"], -signal.SIGABRT, stderr=b"7:26: Nova trap: index out of range\n")
                result(exe, ["error"]*2, -signal.SIGABRT, stderr=b"5:36: Nova trap: overflow\n")


def audit(cli, old, kits, root):
    probe = build_probe(root, kits[0])
    path = root/"module.nova"
    seen = []
    for label, src, _ in expanded():
        before = checked(old, src)
        after = checked(kits[0], src)
        assert after == checked(kits[1], src)
        changed = before != after
        assert changed == (label in ("chained-read", "two-projections")), label
        if changed:
            assert before[0]["reason"] == "body" and not after[0]
            path.write_bytes(src)
            assert not run([cli, "--library", "--check", path])
        seen.append((label, changed, bool(after[1])))
    assert len(seen) == 75
    print(json.dumps(dict(old=seen)), flush=True)
    for label, body, expected, field in extra():
        src = (PREFIX + body + "\n").encode()
        before = checked(old, src)
        error, code = checked(kits[0], src)
        assert (error, code) == checked(kits[1], src)
        assert before[0] and before[0]["reason"] == "body", label
        assert ("ok" if not error else error["reason"]) == expected, (label, error)
        path.write_bytes(src)
        p = sp.run([cli, "--library", "--check", "--diagnostics=json", path],
                   capture_output=True, timeout=30)
        assert not p.stdout and p.returncode in (0, 1)
        ordinary = json.loads(p.stderr) if p.returncode else {}
        span = None
        if not error:
            assert not ordinary and code
            for cc in ("gcc", "clang"):
                assert not run([cc, "-std=c11", "-pedantic-errors", "-x", "c", "-",
                                "-fsyntax-only"], input=code)
        elif expected != "body":
            assert ordinary and ordinary["pos"] == error["pos"], (label, ordinary, error)
        if field:
            q = sp.run([probe], input=src, capture_output=True, timeout=30)
            assert q.returncode == 2 and json.loads(q.stderr) == error
            span = list(map(int, q.stdout.split()))
            assert len(span) == 2 and src[slice(*span)] == field.encode()
            assert ordinary["message"] == "unknown field "+field
        print(json.dumps(dict(name=label, src=digest(src), error=error, a3=ordinary.get("code"),
                              detail=span, code=digest(code) if code else None), sort_keys=True), flush=True)
        if label == "compute":
            application(cli, kits, src, root)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS projections.py NOVA A15 CHAIN_GCC CHAIN_CLANG")
    cli, old, *kits = (Path(p).absolute() for p in sys.argv[1:])
    with TemporaryDirectory() as work:
        audit(cli, old, kits, Path(work))
