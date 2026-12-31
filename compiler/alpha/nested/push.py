"""Additional root position. Observe the last free slot and its successor."""
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory

from constructors import checked, digest, refusal, run
from exercise import build, result
from transition import unit


def application(n):
    values = ["p.n", "q.v.n"] * (n//2)
    src = unit(values)[0].decode()
    start = "fn fill(p: Value, q: Pair) -> Many { return Many { "
    replacement = "fn fill(p: Value, q: Pair, xs: &mut Array<Many>) { xs.push(Many { "
    assert src.count(start) == 1 and src.endswith(" } }\n")
    src = src.replace(start, replacement).removesuffix(" } }\n")+" }) }\n"
    check = "".join(f"    if (out.f_f{i} != {13 if i%2 == 0 else 29}) return 4;\n"
                    for i in range(n))
    body = """
int main(int argc, char **argv) {
    (void)argv;
    S_Many out = {0};
    NStack stack = {.data=&out, .capacity=1};
    Array_0_Many xs = {enter_frame(&stack), 0, &out};
    fn_fill((S_Value){13}, (S_Pair){{29}}, &xs);
    if (xs.len != 1 || stack.top != 1) return 3;
""" + check + """
    if (argc > 1) fn_fill((S_Value){32}, (S_Pair){{54}}, &xs);
    leave_frame(&xs.frame);
    return 0;
}
"""
    return src.encode(), body.encode()


def probe(cli, old, kits, root):
    path = root/"push.nova"
    exe = root/"probe"
    for n in (128, 256):
        raw, main = application(n)
        path.write_bytes(raw)
        plain = run([cli, "--library", "--emit-c", path])
        refusal(old, raw)
        error, code = checked(kits[0], raw)
        assert not error and checked(kits[1], raw) == (None, code)
        pos = f"{n+5}:52"
        for tag, unit_c in (("A3",plain),("candidate",code)):
            for cc in ("gcc","clang"):
                for san in (False,True):
                    build(exe, unit_c+main, cc, san, ["-fno-inline"])
                    result(exe, [])
                    result(exe, ["error"], -signal.SIGABRT,
                           stderr=f"{pos}: Nova trap: stack capacity\n".encode())
            print(n, tag, digest(raw), digest(unit_c), pos, 8, flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS push.py NOVA CHAIN_GCC WIDE_GCC WIDE_CLANG")
    cli, old, *kits = (Path(p).absolute() for p in sys.argv[1:])
    with TemporaryDirectory() as work:
        probe(cli, old, kits, Path(work))
