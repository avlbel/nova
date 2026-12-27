"""Check the code on the call path, independent of the timing harness."""
import argparse
from pathlib import Path
import re
import subprocess as sp
import tempfile

from common import PROFILES, fingerprint, read, sections, write
from engine import NOVA
from timed import DRIVER, HEADER, matrix, unit


def variants():
    for profile, task, modes in matrix():
        for mode in modes:
            if mode in (*NOVA, "c", "small"):
                yield profile, task, mode


def inspect(tmp, profile, task, mode, detail=False):
    def run(*cmd):
        return sp.run(cmd, cwd=tmp, capture_output=True, check=True, text=True, timeout=30)

    cc = profile.split("-")[0]
    nova = mode in NOVA
    (tmp / "work.c").write_text(unit(task, mode))
    compile_c = [cc, *PROFILES[profile], "-std=c11", "-c", "work.c", "-o", "work.o"]
    run(*compile_c)
    obj = (tmp / "work.o").read_bytes()
    run(cc, "-O2", "-fPIE", "-std=c11", "-I", HEADER.parent, "-I", ".",
        *(["-DNOVA"] if nova else []), DRIVER, "work.o", "-o", "app")
    # Ask for diagnostics separately. Require identity with the uninstrumented object.
    flags = (["-fopt-info-vec-all", "-fopt-info-inline-optimized"] if cc == "gcc" else
             ["-Rpass=(loop-vectorize|inline)", "-Rpass-missed=loop-vectorize"])
    report = run(*compile_c, *flags).stderr
    assert (tmp/"work.o").read_bytes() == obj
    if cc == "gcc":
        reports = re.findall(r"loop vectorized using (\d+) byte vectors", report)
    else:
        reports = ["x".join(pair) for pair in re.findall(
            r"vectorized loop \(vectorization width: (\d+), interleaved count: (\d+)\)", report)]
    asm = run("objdump", "-d", "--no-show-raw-insn", "-M", "intel", "app").stdout
    bodies = dict(re.findall(r"^[0-9a-f]+ <([^>]+)>:\n([^\n]+(?:\n[^\n]+)*)", asm, re.M))
    sizes = {name: int(n, 16) for n, name in re.findall(
        r"^[0-9a-f]+ ([0-9a-f]+) [tT] (\S+)$", run("nm", "-S", "--defined-only", "app").stdout, re.M)}
    entry = "fn_run" if nova else "fn_run_plain"
    work = "fn_work" if nova else "work"
    charge = "fn_charge" if nova else "charge"
    # Only follow direct calls or tail calls. Ignore local jumps to label+offset.
    path = [entry]
    for name in path:
        for target in re.findall(r"\b(?:call|jmp) +[0-9a-f]+ <([^+>]+)>", bodies[name]):
            if target not in path and target.split(".")[0] in (work, charge):
                path.append(target)
    def vector_stores(body):
        return "".join(re.findall(r"\bv?mov(?:dqu|ups|upd) +([XY])MMWORD PTR", body))

    stores = "".join(vector_stores(bodies[k]) for k in path)
    separate = vector_stores(bodies.get(work, ""))
    assert bool(reports) == bool(stores), (profile, task, mode, reports, stores)
    if detail:
        print(report)
        for k in path + ([work] if work in bodies and work not in path else []):
            print(k, bodies[k], sep="\n")
    return dict(profile=profile, task=task, mode=mode, unit=fingerprint((tmp / "work.c").read_bytes()),
                obj=fingerprint(obj),
                binary=fingerprint((tmp / "app").read_bytes()), text=sections(tmp/"work.o"),
                entry=sizes[entry], work=sizes.get(work, 0), charge=sizes.get(charge, 0),
                path=" ".join(path), reports=" ".join(reports), stores=stores, separate=separate)


def verify(rows, manifests):
    datasets = [{(r["profile"], r["task"], r["mode"]): r for r in read(file)} for file in manifests]
    groups = {}
    for key, row in zip(variants(), rows, strict=True):
        assert tuple(row[k] for k in ("profile", "task", "mode")) == key
        assert row["unit"] == fingerprint(unit(key[1], key[2]))
        assert not row["separate"] or int(row["work"]) > 0
        assert set(row["stores"] + row["separate"]) <= {"X", "Y"}
        for items in datasets:
            assert all(row[field] == items[key][field] for field in ("unit", "obj", "binary"))
        assert 0 < int(row["entry"]) <= int(row["text"])
        assert len(bytes.fromhex(row["obj"])) == len(bytes.fromhex(row["binary"])) == 32
        assert bool(row["stores"]) == bool(row["reports"])
        groups.setdefault(key[0], []).append(row)
    for profile, block in groups.items():
        print(profile, "total", len(block), "work calls", sum(len(r["path"].split()) > 1 for r in block),
              "vector stores", sum(bool(r["stores"]) for r in block))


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
