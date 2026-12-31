"""Additional A15.2 tests after the initial matrix. Compare raw command output."""
from collections import Counter
import json
from pathlib import Path
import random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from constructors import digest, expanded, extra, PREFIX, run
from exercise import build, result


def responses(kit, raw):
    def one(name, *args):
        p = sp.run([kit/name, *args], input=raw, timeout=30, capture_output=True)
        assert p.returncode in (0, 2)
        return p.returncode, p.stdout, p.stderr
    return one("check"), one("emit", "--diagnostics=json")


def cases():
    # 127 projections and a literal fit exactly. One more field overflows.
    # Rotate the unsupported input through both ends and the middle.
    for n in (128, 129):
        for i in (0,n//2,n-1):
            values = ["p.n"]*n
            values[i] = "77"
            yield f"literal-{n}-{i}", values, n == 128
    # Hold the node count fixed at 256, 257 and 258, varying the operand
    # order and using one or two loads. All operands are simple reads.
    for n, deep in ((100,55),(100,56),(100,57)):
        for seed in range(8):
            values = ["p.n"]*(n-deep) + ["q.v.n"]*deep
            random.Random(31251+seed).shuffle(values)
            yield f"plain-{n}-{deep}-{seed}", values, n*2+deep+1 <= 256


def unit(values):
    src = ("struct Value { n: usize }\nstruct Pair { v: Value }\nstruct Many {\n"
           + "".join(f"f{i}: usize\n" for i in range(len(values)))
           + "}\nfn fill(p: Value, q: Pair) -> Many { return Many { "
           + ", ".join(f"f{i}: {v}" for i,v in enumerate(values)) + " } }\n")
    oracle = {"p.n": 13, "q.v.n": 29, "77":77}
    main = ("\nint main(void){S_Many v=fn_fill((S_Value){13},(S_Pair){{29}});\n"
            + "".join(f"if(v.f_f{i}!={oracle[v]})return 1;\n" for i,v in enumerate(values))
            + "return 0;}\n")
    return src.encode(), main.encode()


def audit(cli, old, kits, root):
    known = [src for _, src, _ in expanded()]
    known.extend((PREFIX+body+"\n").encode() for _,body,_,_ in extra())
    stats = Counter()
    for raw in known:
        standard = responses(old,raw)
        assert standard == responses(kits[0],raw) == responses(kits[1],raw)
        stats[standard[1][0]] += 1
    assert stats == {0:41,2:59}
    print("unchanged", len(known), stats[0], stats[2], flush=True)
    file = root/"program.nova"
    exe = root/"trial"
    for label, values, small in cases():
        src, main = unit(values)
        file.write_bytes(src)
        plain = run([cli, "--library", "--emit-c", file])
        initial = responses(old, src)
        modified = responses(kits[0], src)
        assert modified == responses(kits[1],src)
        assert initial[0] == modified[0] == (0,b"",b"")
        assert (initial[1][0] == 0) == small
        supported = small or "77" not in values
        assert (modified[1][0] == 0) == supported
        if small or not supported:
            assert initial == modified
        if not small:
            assert not initial[1][1] and json.loads(initial[1][2])["code"] == "B4_EMIT"
        units = [plain]
        if supported:
            assert not modified[1][2] and modified[1][1]
            units.append((kits[0]/"prefix.h").read_bytes()+modified[1][1])
        for code in units:
            for cc in ("gcc","clang"):
                build(exe, code+main, cc, False, ["-fno-inline"])
                result(exe, [])
        print(label, digest(src), 1+sum(v.count(".")+1 for v in values),
              initial[1][0], modified[1][0], 2*len(units), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS transition.py NOVA CHAIN_GCC WIDE_GCC WIDE_CLANG")
    cli, old, *kits = (Path(p).absolute() for p in sys.argv[1:])
    with TemporaryDirectory() as work:
        audit(cli, old, kits, Path(work))
