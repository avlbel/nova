"""Hold the machine bytes of map_trailing_zeros fixed while varying linked offsets."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.bits.build import HERE, build, digest
from versus_c.bits.data import make_inputs, plan
from versus_c.bits.measure import collect, edge_checks, metadata, print_summary, validate
from versus_c.calls.measure import read, write

OP = "trailing_zeros"
FLAGS = ["-O3", "-march=x86-64"]
ROUNDS, SEED = 60, 191221
OFFSETS = range(0, 65, 16)
MODES = ("c", "auto")


def symbol(app):
    name = "map_"+OP
    line, = [l for l in sp.check_output(["nm", "-S", app], text=True).splitlines()
             if l.endswith(" T "+name)]
    addr, length, _, _ = line.split()
    asm = sp.check_output(["objdump", "-d", "--insn-width=16", "--disassemble="+name, app], text=True)
    raw = b"".join(bytes.fromhex(l.split("\t")[1]) for l in asm.splitlines() if "\t" in l)
    assert len(raw) == int(length, 16) > 0
    return dict(addr=int(addr, 16), size=len(raw), body=sha256(raw).hexdigest())


def compile_all(tmp):
    records = []
    for mode in MODES:
        folder = tmp/(mode+"0")
        original = build(folder, mode, cc="clang", flags=FLAGS)
        for offset in OFFSETS:
            key = mode+str(offset)
            app = tmp/key/"app"
            if offset:
                app.parent.mkdir()
                pad = app.parent/"pad.o"
                sp.run(["cc", "-x", "assembler", "-c", "-o", pad, "-"], check=True, text=True,
                       input=f'.text\n.fill {offset},1,0x90\n.section .note.GNU-stack,"",@progbits\n')
                sp.run(["clang", *FLAGS, folder/"driver.o", pad, folder/"work.o", "-o", app],
                       check=True)
            else:
                assert original["binary"] == digest(app)
            records.append(dict(key=key, mode=mode, offset=offset, **symbol(app), binary=digest(app),
                                driver=digest(folder/"driver.o"), kernel=digest(folder/"work.o")))
    return records


def pairs(records):
    assert [(r["mode"], int(r["offset"])) for r in records] == [
        (mode, offset) for mode in MODES for offset in OFFSETS]
    assert len({r["body"] for r in records}) == 1, "machine bodies differ"
    assert len({r["driver"] for r in records}) == 1
    assert len({int(r["size"]) for r in records}) == 1
    assert len({r["kernel"] for r in records}) == 2
    matches = {}
    out = [(OP, "c0", "c0"), (OP, "c0", "auto0")]
    for mode in MODES:
        rows = [r for r in records if r["mode"] == mode]
        assert len({r["kernel"] for r in rows}) == 1
        start = int(rows[0]["addr"])
        for r in rows:
            addr, offset = int(r["addr"]), int(r["offset"])
            assert r["key"] == mode+str(offset) and addr-start == offset
            if offset:
                out.append((OP, mode+"0", r["key"]))
            if offset < 64:
                matches.setdefault(addr%64, []).append(r["key"])
    assert len(matches) == 4 and all(len(v) == 2 for v in matches.values())
    for _, (a, b) in sorted(matches.items()):
        if (OP, a, b) not in out:
            out.append((OP, a, b))
    return out


def bench(root, tmp):
    if root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = metadata(cpu, ROUNDS, SEED, tools=False)
    env.update(flags=FLAGS, tool="clang")
    records = compile_all(tmp)
    schedule = plan(pairs(records), ROUNDS, SEED)
    print("edges", edge_checks(tmp, [r["key"] for r in records], lambda _: (OP,)), flush=True)
    inputs = make_inputs(tmp)
    collect(root, tmp, schedule, ROUNDS, env)
    write(root/"builds.csv", records)
    write(root/"inputs.csv", inputs)


def report(root):
    env = json.loads((root/"env.json").read_text())
    assert env["tool"] == "clang" and env["flags"] == FLAGS
    records = read(root/"builds.csv")
    results = validate(root, plan(pairs(records), ROUNDS, SEED), ROUNDS, SEED)
    print_summary(results)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args.run, Path(tmp))
    report(args.run or HERE/"layout")
