"""Additional boundary. Whole-constructor limit in ordered_c, independent of check."""
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from projections import PREFIX, run


def unit(depth, n):
    if depth == 2:
        prefix, parameter, item = PREFIX, "p: Pair", "p.a.n"
    else:
        prefix, parameter, item = PREFIX.split("struct Pair")[0], "p: Field", "p.n"
    members = "".join(f"f{i}: usize\n" for i in range(n))
    init = ", ".join(f"f{i}: {item}" for i in range(n))
    return (prefix + "struct Many {\n" + members + "}\n" +
            "fn fill(" + parameter + ") -> Many { return Many { " + init + " } }\n").encode()


def width(cli, owner, old, kits, root):
    print("depth fields nodes kit check emit body_bytes")
    for depth, last in [(1, 127), (2, 85)]:
        for n in (last-1, last, last+1, last+2):
            raw = unit(depth, n)
            path = root/"test.nova"
            path.write_bytes(raw)
            assert not run([cli, "--library", "--check", path])
            group = [("gcc", kits[0]), ("clang", kits[1])]
            if depth == 1:
                group += [("owner", owner), ("A15", old)]
            bodies = set()
            for name, kit in group:
                assert not run([kit/"check"], input=raw)
                p = sp.run([kit/"emit", "--diagnostics=json"], input=raw,
                           capture_output=True, timeout=30)
                nodes = (depth+1)*n+1
                if nodes <= 256:
                    assert not p.returncode and not p.stderr and p.stdout
                    for cc in ("gcc", "clang"):
                        assert not run([cc, "-std=c11", "-pedantic-errors", "-x", "c",
                                        "-fsyntax-only", "-"], input=(kit/"prefix.h").read_bytes()+p.stdout)
                else:
                    assert p.returncode == 2 and not p.stdout
                    assert p.stderr == (b'{"code":"B4_EMIT","reason":"generation",'
                                        b'"pos":null,"span":null}\n')
                bodies.add(p.stdout)
                print(depth, n, nodes, name, 0, p.returncode, len(p.stdout), flush=True)
            assert len(bodies) == 1


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 6:
        raise SystemExit("python3 -BS width.py NOVA OWNER A15 CHAIN_GCC CHAIN_CLANG")
    cli, owner, old, *kits = (Path(p).absolute() for p in sys.argv[1:])
    with TemporaryDirectory() as work:
        width(cli, owner, old, kits, Path(work))
