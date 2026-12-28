"""Audit the two exports, their private body and the n=0 path in the short experiment."""
import argparse
from itertools import product
from pathlib import Path
import re
import subprocess as sp
import tempfile

from common import PROFILES, TASKS, fingerprint, read, sections, write
from timed import DRIVER, HEADER, unit

RUN, WORK, LOOP = "fn_run", "fn_work", "nova_map_work"


def variants():
    profiles = [p for p in PROFILES if p.endswith(("-normal", "-haswell"))]
    return product(profiles, (t for t in TASKS if t != "branch"), ("early", "shared"))


def zero_path(profile, body):
    # Fixed x86-64 artifacts only. Follow reps>0, then the first test of n (or work's result).
    code = [line.split() for line in body.splitlines()]
    pos = {line[0][:-1]: i for i, line in enumerate(code)}
    branches = [i for i, line in enumerate(code) if line[1].startswith("j")]
    first, j = branches[:2]
    assert code[first-1][1:] == ["test", "rdx,rdx"] and code[first][1] == "je"
    if code[j][1] == "jmp":
        j = pos[code[j][2]] + 2
    load, test, gate = code[j-2:j+1]
    if load[1] == "call":
        assert load[3] == "<fn_work>" and profile == "gcc-normal"
        reg = "rax"
    else:
        reg, src = re.fullmatch(r"mov (\w+),QWORD PTR \[(\w+)\+0x18\]", " ".join(load[1:])).groups()
        assert src == "rdi" or any(line[1:] == ["mov", src+",rdi"] for line in code[:j-2])
    assert test[1:] == ["test", reg+","+reg] and gate[1] in ("je", "jne")
    zero = pos[gate[2]] if gate[1] == "je" else j+1
    end = next(row for row in code[zero:] if row[1].startswith(("j", "ret", "call")))
    if profile.endswith("-haswell"):
        assert end[1] == "ret"
    else:
        assert code[zero][1] in ("inc", "add") and end[1] in ("je", "jne")
    return " ".join((gate[0][:-1], code[zero][0][:-1], end[0][:-1], end[1]))


def inspect(tmp, profile, task, mode, detail=False):
    def run(*cmd):
        return sp.run(cmd, check=True, cwd=tmp, capture_output=True, timeout=30, text=True)

    cc = profile.split("-")[0]
    c = unit(task, mode)
    (tmp/"work.c").write_text(c)
    compile_c = [cc, *PROFILES[profile], "-std=c11", "-c", "work.c", "-o", "work.o"]
    run(*compile_c)
    obj = (tmp/"work.o").read_bytes()
    run(cc, "-O2", "-fPIE", "-std=c11", "-I", HEADER.parent, "-I", ".", "-DNOVA",
        DRIVER, "work.o", "-o", "app")
    flag = "-fopt-info-vec-optimized" if cc == "gcc" else "-Rpass=loop-vectorize"
    log = run(*compile_c, flag).stderr
    assert (tmp/"work.o").read_bytes() == obj
    widths = re.findall(r"loop vectorized using (\d+) byte vectors", log)
    widths += ["x".join(m) for m in re.findall(
        r"vectorized loop \(vectorization width: (\d+), interleaved count: (\d+)\)", log)]
    asm = run("objdump", "-d", "--no-show-raw-insn", "-M", "intel", "app").stdout
    bodies = dict(re.findall(r"^[0-9a-f]+ <([^>]+)>:\n([^\n]+(?:\n[^\n]+)*)", asm, re.M))
    sizes = {name: int(n, 16) for n, name in re.findall(
        r"^[0-9a-f]+ ([0-9a-f]+) [tT] (\S+)$", run("nm", "-S", "--defined-only", "app").stdout, re.M)}
    assert [s for s in sizes if s.startswith(LOOP)] == ([LOOP] if mode == "shared" else [])
    stores, calls = {}, {}
    for symbol in (RUN, WORK, LOOP):
        body = bodies.get(symbol, "")
        calls[symbol] = re.findall(r"\b(?:call|jmp) +[0-9a-f]+ <((?:fn_|nova_map_)\w+)>", body)
        stores[symbol] = "".join(re.findall(r"\bv?mov(?:dqu|ups|upd) +([XY])MMWORD PTR", body))
        if detail and body:
            print(symbol, body, sep="\n")
    assert not calls[LOOP]
    assert bool(widths) == any(stores.values())
    if mode == "shared":
        assert calls[RUN] == calls[WORK] == [LOOP] and not stores[RUN] and not stores[WORK]
    else:
        assert calls[RUN] == ([WORK] if profile == "gcc-normal" else []) and not calls[WORK]
    if detail:
        print(log)
    return dict(profile=profile, task=task, mode=mode, unit=fingerprint(c), obj=fingerprint(obj),
                binary=fingerprint((tmp/"app").read_bytes()), text=sections(tmp/"work.o"),
                run=sizes[RUN], work=sizes[WORK], private=sizes.get(LOOP, 0),
                from_run=" ".join(calls[RUN]), from_work=" ".join(calls[WORK]),
                stores_run=stores[RUN], stores_work=stores[WORK], stores_private=stores[LOOP],
                reports=" ".join(widths), zero=zero_path(profile, bodies[RUN]))


def verify(rows, manifests):
    datasets = [{(r["profile"], r["task"], r["mode"]): r for r in read(file)} for file in manifests]
    sizes = {}
    for key, row in zip(variants(), rows, strict=True):
        p, t, mode = key
        assert (row["profile"], row["task"], row["mode"]) == key
        assert row["unit"] == fingerprint(unit(t, mode))
        assert len(bytes.fromhex(row["obj"])) == len(bytes.fromhex(row["binary"])) == 32
        assert 0 < sum(int(row[k]) for k in ("run", "work", "private")) <= int(row["text"])
        assert row["zero"].endswith(" ret") == p.endswith("-haswell")
        assert (row["from_run"] == row["from_work"] == LOOP) == (mode == "shared")
        assert (int(row["private"]) > 0) == (mode == "shared")
        markers = [row["stores_"+s] for s in ("run", "work", "private")]
        assert bool(row["reports"]) == any(markers) and set("".join(markers)) <= {"X", "Y"}
        if p.endswith("-haswell"):
            assert list(map(bool, markers)) == ([True, True, False] if mode == "early"
                                                else [False, False, True])
        for data in datasets:
            assert all(row[field] == data[key][field] for field in ("unit", "obj", "binary"))
        sizes[key] = int(row["text"])
        if mode == "shared":
            early = sizes[p, t, "early"]
            print(p, t, early, sizes[key], f"{100*(1-sizes[key]/early):.2f}%")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    option = parser.add_mutually_exclusive_group()
    option.add_argument("--new", type=Path)
    option.add_argument("--inspect", nargs=3, metavar=("PROFILE", "TASK", "MODE"))
    parser.add_argument("--compare", type=Path, nargs="+", default=[])
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.inspect or args.new:
        with tempfile.TemporaryDirectory() as work:
            if args.inspect:
                assert tuple(args.inspect) in set(variants())
                print(inspect(Path(work), *args.inspect, detail=True))
                raise SystemExit
            write(args.new, [inspect(Path(work), *key) for key in variants()])
    verify(read(args.new or Path(__file__).with_suffix(".csv")), args.compare)
