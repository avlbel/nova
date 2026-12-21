"""Relink the same compact object at four placements and measure sensitivity."""

from functools import partial
from pathlib import Path
import re
from statistics import median
import subprocess as sp
from time import perf_counter_ns

from short_time import ct, lt, levels, runtime, short
from versus_c.llvm01.placement import GAPS, LOOPS, MODES, PEERS, matching, pairs

SEED = 201413


def position(exe, symbol):
    out = sp.check_output(["nm", "-n", exe], text=True)
    symbols = {
        s[2]: int(s[0], 16) for line in out.splitlines() if len(s := line.split()) == 3
    }
    return symbols["main"], symbols[symbol]


def hot(body, entry, mode):
    if mode not in LOOPS:
        return 0, "-"
    start = entry + LOOPS[mode]
    # The loop is 62 bytes on both archived builds. Exclude only the
    # displacement of the exit to fn_work+0x18. Assert the destination first.
    code = {}
    for line in body.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )+)", line)
        if m:
            for j, b in enumerate(bytes.fromhex(m[2])):
                code[int(m[1], 16) + j] = b
    data = bytes(code[i] for i in range(start, start + 62))
    assert data[:4] == bytes.fromhex("48 83 c6 02") and data[-2:] == b"\xeb\xc2"
    assert data[7:9] == b"\x0f\x84"
    assert (
        start + 13 + int.from_bytes(data[9:13], "little", signed=True) == entry + 0x18
    )
    return start, runtime.digest(data[:9] + data[13:])


def shift(folder, mode, gap):
    if not gap:
        sp.run(
            [
                "gcc",
                *runtime.FLAGS,
                "-std=c11",
                *(["-DGOOSE"] if mode == "goose" else []),
                "-c",
                "driver.c",
                "-o",
                "driver.o",
            ],
            cwd=folder,
            check=True,
        )
        sp.run(
            [
                "gcc",
                *runtime.FLAGS,
                "driver.o",
                "work.o",
                "-lm",
                "-ldl",
                "-lpthread",
                "-o",
                "relink",
            ],
            cwd=folder,
            check=True,
        )
        assert (folder / "relink").read_bytes() == (folder / "app").read_bytes()
        return folder / "app"
    dest = folder / str(gap)
    dest.mkdir()
    asm = f'.text\n.balign 16\n.fill {gap},1,0x90\n.section .note.GNU-stack,"",@progbits\n'
    sp.run(
        ["gcc", "-x", "assembler", "-c", "-", "-o", "gap.o"],
        input=asm,
        text=True,
        cwd=dest,
        check=True,
    )
    sp.run(
        [
            "gcc",
            *runtime.FLAGS,
            "-std=c11",
            *(["-DGOOSE"] if mode == "goose" else []),
            "driver.o",
            dest / "gap.o",
            "work.o",
            "-lm",
            "-ldl",
            "-lpthread",
            "-o",
            dest / "app",
        ],
        cwd=folder,
        check=True,
    )
    return dest / "app"


def reference(rows):
    prior = {}
    for folder in ("route_speed19", "o1_speed19"):
        for r in runtime.read(runtime.HERE / folder / "builds.csv"):
            prior[r["case"], r["tool"], r["mode"]] = r
    positions = {}
    loops = set()
    for r in rows:
        mode, gap = r["base"], int(r["gap"])
        assert r["mode"] == mode + str(gap) and gap in GAPS
        old = prior[r["case"], r["tool"], mode]
        assert all(r[k] == old[k] for k in ("obj", "source", "payload", "symbol"))
        if gap == 0:
            assert r["binary"] == old["binary"] and r["assembly"] == old["assembly"]
        address = int(r["entry"])
        key = r["tool"], mode
        # GCC may align its .text more strictly than the padding quantum.
        # Require the observed offsets, never infer them from padding alone.
        expected = (
            {
                "c": (0, 0, 0, 64),
                "skip": (0, 0, 0, 64),
                "cpp": (0, 32, 32, 64),
                "goose": (0, 0, 0, 0),
            }
            if key[0] == "gcc"
            else {}
        )
        offset = expected.get(mode, GAPS)[GAPS.index(gap)]
        place = (int(r["main"]), address - offset, r["driver_obj"])
        assert positions.setdefault(key, place) == place, (
            key,
            gap,
            positions[key],
            place,
        )
        if mode in LOOPS:
            assert int(r["loop"]) == address + LOOPS[mode]
            loops.add(r["body"])
    assert len(loops) == 1
    for tool in runtime.TOOLCHAINS:
        assert positions[tool, "route"] == positions[tool, "o1"]


class Placement(ct.Study):
    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for mode, kernel in case.kernels.items():
                    for gap in GAPS:
                        yield (name, tool, mode + str(gap)), kernel

    def prepare(self, tmp, sanitize=False, inspect=False):
        if sanitize:
            raise ValueError("use short_time.py --sanitize for these inputs")
        lt.lc.sc.select(19, Path(runtime.os.environ["NOVA_LLVM_LIB"]))
        paths, rows, ready, original = {}, {}, {}, {}
        for key, kernel in self.programs():
            name, tool, label = key
            mode = kernel.mode
            gap = int(label[len(mode) :])
            folder = tmp / (tool + "_" + mode)
            if (tool, label) not in ready:
                if not gap:
                    original[tool, mode] = runtime.build(
                        folder, tool, kernel, False, self.driver_bytes
                    )
                base = original[tool, mode]
                start = perf_counter_ns()
                exe = shift(folder, mode, gap)
                ns = perf_counter_ns() - start if gap else base["ns"]
                assert runtime.digest((folder / "work.o").read_bytes()) == base["obj"]
                main, entry = position(exe, base["symbol"])
                body = runtime.disassembly(exe, base["symbol"])
                assert "<" + base["symbol"] + ">" in runtime.disassembly(exe, "main")
                loop, code = hot(body, entry, mode)
                report = dict(
                    base,
                    mode=label,
                    base=mode,
                    gap=gap,
                    main=main,
                    entry=entry,
                    loop=loop,
                    body=code,
                    driver_obj=runtime.digest((folder / "driver.o").read_bytes()),
                    binary=runtime.digest(exe.read_bytes()),
                    assembly=runtime.digest(body.encode()),
                    size=exe.stat().st_size,
                    ns=ns,
                )
                ct.verify(exe, kernel)
                ready[tool, label] = exe, report
                if inspect:
                    print(tool, label, main, entry, loop, body)
            exe, report = ready[tool, label]
            paths[key] = exe
            rows[key] = dict(case=name, **report)
            for xs, ys, _ in self.cases[name].samples.values():
                assert self.invoke(exe, xs, 2)[0] == ys
        builds = list(rows.values())
        reference(builds)
        print("checked", len(ready), "builds", len(builds), "tasks", flush=True)
        return paths, builds

    def replay(self, root):
        groups = super().replay(root)
        reference(runtime.read(root / "builds.csv"))
        assert (root / "inputs.csv").read_bytes() == (
            runtime.HERE / "route_speed19/inputs.csv"
        ).read_bytes()
        return groups


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    ratios = {}
    for k, g in groups.items():
        scores = runtime.ratios(g)
        ratios.setdefault(k[3:], {})[k[:3]] = scores
        if k[3] == k[4] and abs(scores[0] - 1) > 0.05:
            print("noise", k, round((scores[0] - 1) * 100, 2))
    print("A B median% min..max within110 all-splits-faster")
    for pair in pairs():
        if pair not in ratios:
            continue
        rows = ratios[pair]
        values = [x[0] for x in rows.values()]
        assert len(values) == 54
        print(
            *pair,
            round((median(values) - 1) * 100, 3),
            runtime.band(values),
            sum(v <= 1.10 for v in values),
            sum(max(x) < 1 for x in rows.values()),
        )

    def across(label, key):
        series = [ratios[key(g)] for g in GAPS]
        means = [median(v[0] for v in t.values()) for t in series]
        columns = [[a[k][0] for a in series] for k in series[0]]
        spread = 100 * (max(means) - min(means))
        dev = median(abs(x - 1) * 100 for c in columns for x in c)
        print(
            "across",
            label,
            "spread",
            round(spread, 3),
            "mad-to-one",
            round(dev, 3),
            "changes",
            sum(min(c) < 1 < max(c) for c in columns),
            "over5-both",
            sum(min(c) < 0.95 and max(c) > 1.05 for c in columns),
            "within110-all",
            sum(max(c) <= 1.10 for c in columns),
        )
        return spread, dev

    span, d1 = across("entry", lambda g: (f"route{g}", f"o1{g}"))
    _, d2 = across("loop", lambda g: (f"route{g}", f"o1{matching(g)}"))
    print("placement gate", span >= 10 and d2 <= d1 / 2)
    for m in PEERS:
        if (m + "0", "route0") not in ratios:
            continue
        across(m, lambda g: (f"{m}{g}", f"route{g}"))
    print("peak KiB", max(max(row[3:]) for g in groups.values() for row in g))


if __name__ == "__main__":
    with levels.profiles(short.Short) as p:
        workload = partial(
            ct.workload, modes=MODES, pairs=tuple(pairs()), kernel=lt.program(p)
        )
        study = Placement({t: workload(t) for t in ct.TASKS}, SEED, 32, ct.DRIVER)
        runtime.cli(study, runtime.HERE / "place_speed", report)
