"""Separate placement of fn_work and its 48-byte loop on one Clang x86-64 build."""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
import os
from pathlib import Path
from random import Random
import resource
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import usize_offset as old
from usize_compact import DRIVER, HERE, NOVA, check, invoke, model, samples, source
from usize_report import details
from runtime import Study, digest, read, ratios
from versus_c.residue.series import Case

f = old.f
ROOT = HERE / "usize-grid"
KINDS = {"c": "c", "b": "both"}
MODES = tuple(k + i + h for k in KINDS for i in "01" for h in "12")
TEXT_BASE = 0x1200
MAIN = 0x1240
ENTRY = 0x1a40
PRIMARY = "131071-regular"
PAIRS = {
    "loop": [(k + i + "2", k + i + "1") for k in KINDS for i in "01"],
    "entry": [(k + "0" + h, k + "1" + h) for k in KINDS for h in "12"],
    "source": [("c" + i + h, "b" + i + h) for i in "01" for h in "12"],
    "self": [(k + i + "2", k + i + "2") for k in KINDS for i in "01"],
}
COMPARISONS = {pair: name for name, pairs in PAIRS.items() for pair in pairs}
assert len(COMPARISONS) == 16


@dataclass(frozen=True)
class Module:
    mode: str

    @property
    def text(self):
        return source("c") if self.mode[0] == "c" else NOVA

    def original(self):
        return f.Kernel(self.text, KINDS[self.mode[0]])

    def generate(self):
        return self.original().generate()


def inputs(seed):
    half = dict(samples(4, seed))
    data = {}
    for n in (4096, 131071):
        for order in ("regular", "random"):
            key = f"{n}-{order}"
            data[key] = half[key]
        xs, ys, reps = half[f"{n}-regular"]
        other = xs[:]
        end = n & -2
        other[:end:2], other[1:end:2] = xs[1:end:2], xs[:end:2]
        assert all(not x for x in xs[::2]) and all(xs[1::2])
        assert all(not x for x in other[1::2]) and other[:end:2] == xs[1::2]
        if n & 1:
            assert other[-1] == xs[-1] == 0
        target = model(other)
        assert target[:1 + target[0]] == ys[:1 + ys[0]]
        data[f"{n}-reverse"] = other, target, reps
    key = "4096-prefix"
    data[key] = dict(samples(1, seed))[key]
    assert data[key][1][0] == 512
    return data


def positions(mode):
    _, i, h = mode
    return ENTRY + 16 * int(i), ENTRY + 192 + 16 * int(h)


def padded(asm, distance):
    """Keep instructions exactly as emitted. Insert NOPs only at two labels."""
    lines = asm.splitlines(keepends=True)
    (test,) = [i for i, s in enumerate(lines) if s.strip() == "testb\t$1, %dl"]
    (add,) = [i for i, s in enumerate(lines) if s.strip() == "addq\t$2, %rsi"]
    assert test < add - 3 and distance in (192, 208, 224)
    assert lines[test-1].startswith(".LBB") and lines[add-1].startswith(".LBB")
    assert lines[add+2].strip() == "je\t" + lines[test-1].split(":")[0]
    assert lines[add-3].startswith("\tjmp\t") and lines[add-2].strip() == ".p2align\t4, 0x90"
    lines[add-2] = f"\t.org fn_work+{distance}, 0x90\n"
    lines.insert(test-1, f"\t.org fn_work+{distance-136}, 0x90\n")
    return "".join(lines)


def archive():
    refs = {}
    for sub in ("first", "repeat"):
        base = f.ROOT / sub
        offset = HERE / "usize-offset" / sub
        for path in (base, offset):
            assert (path / "SHA256SUMS").read_text() == f.manifest(path)
        for k, kind in KINDS.items():
            (ref,) = [r for r in read(base / "builds.csv")
                      if (r["case"], r["tool"], r["mode"]) == ("half", "clang", kind)]
            stamp = {key: ref[key] for key in ("source", "payload", "obj", "binary", "assembly")}
            assert refs.setdefault(k, stamp) == stamp
        (b32,) = [r for r in read(offset / "builds.csv") if r["mode"] == "b32"]
        assert b32["binary"] == refs["b"]["binary"]
        assert refs.setdefault("loop", b32["loop"]) == b32["loop"]
    assert len(bytes.fromhex(refs["loop"])) == 48
    return refs


def address(exe, symbol):
    body = sp.check_output(["nm", "-S", "--defined-only", exe], text=True)
    (value,) = [s.split()[0] for s in body.splitlines() if s.endswith(" " + symbol)]
    return int(value, 16)


def audit(rows):
    refs = archive()
    assert [r["mode"] for r in rows] == list(MODES)
    assert len({r["driver_obj"] for r in rows}) == 1
    assert len({r["binary"] for r in rows}) == len(rows)
    objects = {}
    for row in rows:
        mode = row["mode"]
        entry, header = positions(mode)
        assert row["tool"] == "clang" and row["case"] == "fixed"
        assert int(row["main"]) == MAIN and int(row["entry"]) == entry
        assert int(row["address"]) == header and row["loop"] == refs["loop"]
        for field in ("obj", "driver_obj", "binary"):
            assert len(bytes.fromhex(row[field])) == 32
        assert objects.setdefault((mode[0], header-entry), row["obj"]) == row["obj"]
        ref = refs[mode[0]]
        for k in ("source", "payload", "orig_obj", "orig_binary", "orig_assembly"):
            assert row[k] == ref[k.removeprefix("orig_")]
        assert row["orig_obj"] != row["obj"]
    assert len(objects) == len(set(objects.values())) == 6


def verify_kit(kit):
    matrix = json.loads((HERE.parents[1] / "bootstrap/loan-install/matrix.json").read_text())
    (expected,) = [r for r in matrix if r["tag"] == "owner-gcc"
                   and r["options"] == ["--array-shrink", "--with-series"]]
    sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=kit, check=True)
    assert f.t.fingerprint(kit / "SHA256SUMS") == expected["manifest"]
    assert f.u.Kernel(NOVA, "owner", kit).generate() == f.SOURCE
    print("B4 owner GCC verified", expected["manifest"], f.STAMP)


def build(tmp):
    refs = archive()
    paths, rows = {}, []
    flags = f.runtime.FLAGS
    for short in KINDS:
        folder = tmp / short
        kernel = Module(short).original()
        ref = f.t.build(folder, "clang", kernel, False, DRIVER)
        assert all(ref[n] == value for n, value in refs[short].items())

        def run(*cmd):
            sp.run(cmd, check=True, timeout=60, cwd=folder)

        run("clang", *flags, "-std=c11", "-S", "work.c", "-o", "work.s")
        asm = (folder / "work.s").read_text()
        run("gcc", *flags, "-std=c11", "-c", "driver.c", "-o", "driver.o")
        driver = f.t.fingerprint(folder / "driver.o")
        for mode in MODES:
            if mode[0] != short:
                continue
            entry, header = positions(mode)
            exe = folder / mode
            patch = padded(asm, header-entry)
            (folder / "grid.s").write_text(patch)
            extra = []
            if entry > ENTRY:
                fill = f'.text\n.fill {entry-ENTRY},1,0x90\n.section .note.GNU-stack,"",@progbits\n'
                (folder / "pad.s").write_text(fill)
                run("gcc", "-c", "pad.s", "-o", "pad.o")
                extra = ["pad.o"]
            start = perf_counter_ns()
            run("clang", "-c", "grid.s", "-o", "grid.o")
            run("gcc", *flags, f"-Wl,--section-start=.text={TEXT_BASE:#x}", "driver.o",
                *extra, "grid.o", "-lm", "-ldl", "-lpthread", "-o", mode)
            ns = perf_counter_ns() - start
            location, body = old.loop(exe)
            assert body == refs["loop"] and location == header
            assert address(exe, "fn_work") == entry and address(exe, "main") == MAIN
            f.verify(exe, kernel)
            paths["fixed", "clang", mode] = exe
            rows.append(dict(case="fixed", tool="clang", mode=mode, ns=ns, size=exe.stat().st_size,
                             source=ref["source"], payload=ref["payload"], orig_obj=ref["obj"],
                             orig_binary=ref["binary"], orig_assembly=ref["assembly"],
                             driver_obj=driver, main=MAIN, entry=entry, address=location, loop=body,
                             obj=f.t.fingerprint(folder / "grid.o"), binary=f.t.fingerprint(exe)))
    audit(rows)
    return paths, rows

def validate(paths):
    for seed in f.t.SEEDS:
        verify_inputs(study(seed))
        data = inputs(seed)
        for exe in paths.values():
            for xs, ys, _ in data.values():
                assert check(exe, xs, 2)[0] == ys
        print("checked", len(paths), "programs", seed, flush=True)


def sanitize(tmp):
    # Instrument both original C sources before assembly. Padding is not timed
    # here and sanitizer code has a different layout.
    paths = {}
    for short in KINDS:
        kernel = Module(short).original()
        for cc in ("gcc", "clang"):
            folder = tmp / (short + cc)
            f.t.build(folder, cc, kernel, True, DRIVER)
            exe = folder / "app"
            f.verify(exe, kernel)
            paths[short, cc] = exe
    validate(paths)


class Grid(Study):
    invoke = staticmethod(invoke)

    def metadata(self, cpu):
        env = old.Offset.metadata(self, cpu)
        env.update(text_base=TEXT_BASE, main=MAIN, entry=ENTRY)
        if self.long:
            env["repeat_factor"] = 16
        return env

    def programs(self):
        for mode, kernel in self.cases["fixed"].kernels.items():
            yield ("fixed", "clang", mode), kernel

    def schedule(self):
        rng = Random(self.seed)
        keys = [(s, a, b) for s in self.cases["fixed"].samples for a, b in COMPARISONS]
        flips = {}
        for key in keys:
            bits = [0, 1] * 16
            rng.shuffle(bits)
            flips[key] = bits
        for i in range(self.rounds):
            rng.shuffle(keys)
            for j, (s, a, b) in enumerate(keys):
                yield dict(round=i, position=j, case="fixed", tool="clang", order=s,
                           a=a, b=b, flip=flips[s, a, b][i])


def study(seed, long=False):
    kernels = {mode: Module(mode) for mode in MODES}
    samples = inputs(seed)
    if long:
        samples = {k: (xs, ys, reps * 16) for k, (xs, ys, reps) in samples.items()}
    case = Case(kernels, samples, tuple(COMPARISONS), f.verify)
    run = Grid({"fixed": case}, seed, 32, DRIVER)
    run.long = long
    return run


def verify_inputs(run):
    sub = ("first", "repeat")[f.t.SEEDS.index(run.seed)]
    archived = {(r["case"], r["order"]): r for r in read(f.ROOT / sub / "inputs.csv")}
    count = 0
    for row in run.inputs():
        order = row["order"]
        if order.endswith("-reverse"):
            continue
        key = ("low" if order.endswith("-prefix") else "half", order)
        assert all(str(row[k]) == archived[key][k] for k in ("count", "inputs", "outputs"))
        assert row["reps"] == int(archived[key]["reps"]) * (16 if run.long else 1)
        count += 1
    assert count == 5


def report(run, root, verbose):
    assert (root / "SHA256SUMS").read_text() == f.manifest(root)
    rows = read(root / "builds.csv")
    audit(rows)
    env = json.loads((root / "env.json").read_text())
    assert (env["text_base"], env["main"], env["entry"]) == (TEXT_BASE, MAIN, ENTRY)
    assert env["cpu"] == 0 and env.get("repeat_factor", 1) == (16 if run.long else 1)
    assert env["owner"] == f.STAMP and env["flags"] == f.runtime.FLAGS and env["host"] == "gcc"
    verify_inputs(run)
    groups = run.replay(root)
    assert len(groups) == 112 and sum(map(len, groups.values())) == 3584
    stats = {}
    print("seed", run.seed, "pairs", 3584)
    for key, pairs in sorted(groups.items()):
        order, a, b = key[2:]
        name = COMPARISONS[a, b]
        if verbose:
            details(key, pairs, run.cases["fixed"].samples[order][2])
        mid, _, _, ba, ab = ratios(pairs)
        stats.setdefault((order, name), []).append((mid, ab, ba))
        if a == b and not .95 <= mid <= 1.05:
            print("noise", order, a, f"{mid:.6f}")
    print("max peak KiB", max(max(row[3:]) for pairs in groups.values() for row in pairs))
    passed = {}
    for (order, name), values in sorted(stats.items()):
        assert len(values) == 4
        low, high = min(map(min, values)), max(map(max, values))
        mids = [v[0] for v in values]
        if name == "source" and order == "4096-prefix":
            print("prefix above 1.10 pooled", sum(x > 1.10 for x in mids),
                  "including directions", sum(max(v) > 1.10 for v in values))
        if name == "loop":
            ok = high <= .90
        elif name == "self":
            ok = min(mids) >= .95 and max(mids) <= 1.05
        else:
            ok = low >= .90 and high <= 1.10
        passed[order, name] = ok
        print(order, name, f"pooled {min(mids):.6f} {max(mids):.6f}",
              f"with_orders {low:.6f} {high:.6f}", ok)
    noisy = sum(not .95 <= v[0] <= 1.05 for (_, name), vs in stats.items()
                if name == "self" for v in vs)
    print("noisy", noisy, "/ 28")
    stable = [{k: v for k, v in r.items() if k != "ns"} for r in rows]
    if run.long:
        sub = ("first", "repeat")[f.t.SEEDS.index(run.seed)]
        assert (ROOT / sub / "SHA256SUMS").read_text() == f.manifest(ROOT / sub)
        assert stable == [{k: v for k, v in r.items() if k != "ns"}
                          for r in read(ROOT / sub / "builds.csv")]
    return passed, stable, noisy


def results(parent, verbose=False, long=False):
    first, second = [report(study(seed, long), parent / sub, verbose)
                     for sub, seed in zip(("first", "repeat"), f.t.SEEDS, strict=True)]
    assert first[1] == second[1]
    for name in PAIRS:
        print("primary", name, all(result[0][PRIMARY, name] for result in (first, second)))
    if long:
        # Counts and primary verdict locked by the two short series at 271b94d.
        recommend = (first[2] + second[2] <= 9 and first[2] <= 7 and second[2] <= 11
                     and all(r[0][PRIMARY, "loop"] for r in (first, second)))
        print("recommend long", recommend)
    return first, second


def main():
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--new", type=Path)
    action.add_argument("--parent", type=Path)
    parser.add_argument("--long", action="store_true", help="16 times more calls per process")
    parser.add_argument("--kit", type=Path, help="owner GCC --array-shrink --with-series from #385")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if not __debug__ or bool(args.kit) != bool(args.check or args.sanitize or args.new):
        parser.error("keep assertions, pair --kit with --check, --sanitize or --new")
    if args.long and (args.check or args.sanitize):
        parser.error("--long affects only timing and replay")
    f.presuppositions()
    if args.kit:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        verify_kit(args.kit.resolve())
        with TemporaryDirectory() as work:
            if args.sanitize:
                sanitize(Path(work))
                return
            paths, rows = build(Path(work))
            validate(paths)
            if args.check:
                return
            assert os.sched_getaffinity(0) == {0}
            args.new.mkdir()
            for sub, seed in zip(("first", "repeat"), f.t.SEEDS, strict=True):
                root = args.new / sub
                study(seed, args.long).run(root, paths, rows)
                (root / "SHA256SUMS").write_text(f.manifest(root))
    default = HERE / "usize-grid-long" if args.long else ROOT
    results(args.new or args.parent or default, args.details, args.long)


if __name__ == "__main__":
    main()
