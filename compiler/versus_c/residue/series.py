"""Interleaved adjacent comparisons, with deterministic replay from the checked-in data."""

from array import array
from dataclasses import dataclass
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
import sys
import tempfile

from trials.pick.programs import DRIVER
from trials.repair.native import invoke
from versus_c.calls.measure import environment, read, write
from versus_c.goose.series import summarize
from versus_c.residue.kernels import TOOLCHAINS, build, digest, disassembly


@dataclass
class Study:
    cases: dict
    seed: int
    rounds: int
    driver_bytes: bytes = DRIVER.read_bytes()

    def schedule(self):
        rng = Random(self.seed)
        keys = [
            (name, tool, order, a, b)
            for name, case in self.cases.items()
            for tool in TOOLCHAINS
            for order in case.samples
            for a, b in case.pairs
        ]
        flips = {}
        for key in keys:
            bits = [0, 1] * (self.rounds // 2)
            rng.shuffle(bits)
            flips[key] = bits
        assert self.rounds % 2 == 0 and len(flips) == len(keys)
        for i in range(self.rounds):
            rng.shuffle(keys)
            for j, key in enumerate(keys):
                name, tool, order, a, b = key
                yield dict(
                    round=i,
                    position=j,
                    case=name,
                    tool=tool,
                    order=order,
                    a=a,
                    b=b,
                    flip=flips[key][i],
                )

    def inputs(self):
        assert sys.byteorder == "little" and array("Q").itemsize == 8

        def fingerprint(xs):
            return digest(array("Q", xs).tobytes())

        for name, case in self.cases.items():
            for order, (xs, ys, reps) in case.samples.items():
                yield dict(
                    case=name,
                    order=order,
                    count=len(xs),
                    reps=reps,
                    inputs=fingerprint(xs),
                    outputs=fingerprint(ys),
                )

    def programs(self):
        for name, case in self.cases.items():
            for tool in TOOLCHAINS:
                for mode, kernel in case.kernels.items():
                    assert mode == kernel.mode
                    yield (name, tool, mode), kernel

    def prepare(self, tmp, sanitize=False, inspect=False):
        driver = DRIVER
        if self.driver_bytes != DRIVER.read_bytes():
            driver = tmp / "driver.c"
            driver.write_bytes(self.driver_bytes)
        builds = []
        paths = {}
        for key, kernel in self.programs():
            name, tool, mode = key
            if sanitize and mode in ("rust", "go"):
                continue
            folder = tmp / ("_".join(key))
            record = build(folder, tool, kernel, sanitize, driver=driver)
            builds.append(dict(case=name, **record))
            exe = folder / "app"
            paths[key] = exe
            case = self.cases[name]
            case.verify(exe, kernel)
            for xs, ys, _ in case.samples.values():
                assert invoke(exe, xs, 2)[0] == ys
            if inspect:
                print(*key, record["binary"], flush=True)
                body = disassembly(exe, record["symbol"])
                print(body)
                if "<fn_classes>" in body:
                    print("fn_classes")
                    print(disassembly(exe, "fn_classes"))
        print("checked", len(builds), flush=True)
        return paths, builds

    def metadata(self, cpu):
        env = environment(cpu)
        env.update(
            seed=self.seed,
            rounds=self.rounds,
            driver=digest(self.driver_bytes),
            gomaxprocs=os.getenv("GOMAXPROCS"),
        )
        env["versions"]["go"] = sp.check_output(["go", "version"], text=True).strip()
        env["goamd64"] = sp.check_output(["go", "env", "GOAMD64"], text=True).strip()
        return env

    invoke = staticmethod(invoke)

    def run(self, root, paths, builds):
        cpu = min(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {cpu})
        env = self.metadata(cpu)
        root.mkdir()
        (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        write(root / "inputs.csv", list(self.inputs()))
        write(root / "builds.csv", builds)
        rows = []
        for row in self.schedule():
            if row["position"] == 0:
                print("round", row["round"] + 1, flush=True, file=sys.stderr)
            name, tool = row["case"], row["tool"]
            xs, ys, reps = self.cases[name].samples[row["order"]]
            times, peaks = [0, 0], [0, 0]
            for i in (row["flip"], 1 - row["flip"]):
                exe = paths[name, tool, row["ab"[i]]]
                got, times[i], peaks[i] = self.invoke(exe, xs, reps)
                assert got == ys and times[i] > 0
            rows.append(dict(row, ns_a=times[0], ns_b=times[1], peak_a=peaks[0], peak_b=peaks[1]))
        write(root / "timing.csv", rows)

    def replay(self, root):
        env = json.loads((root / "env.json").read_text())
        assert (env["seed"], env["rounds"]) == (self.seed, self.rounds)
        assert env["driver"] == digest(self.driver_bytes)
        assert read(root / "inputs.csv") == [
            {k: str(v) for k, v in row.items()} for row in self.inputs()
        ]
        for row, (key, kernel) in zip(read(root / "builds.csv"), self.programs(), strict=True):
            assert (row["case"], row["tool"], row["mode"]) == key
            assert row["source"] == digest(kernel.text.encode())
            if kernel.mode != "goose":
                assert row["payload"] == digest(kernel.generate().encode())
            assert min(int(row[k]) for k in ("ns", "size")) > 0
        groups = {}
        for row, plan in zip(read(root / "timing.csv"), self.schedule(), strict=True):
            assert all(row[k] == str(v) for k, v in plan.items())
            x, y, p, q = [int(row[k]) for k in ("ns_a", "ns_b", "peak_a", "peak_b")]
            assert min(x, y, p, q) > 0
            key = tuple(row[k] for k in ("case", "tool", "order", "a", "b"))
            groups.setdefault(key, []).append((x, y, plan["flip"], p, q))
        for rows in groups.values():
            assert len(rows) == self.rounds and sum(r[2] for r in rows) == self.rounds // 2
        return groups

    def report(self, root):
        groups = self.replay(root)
        print("case tool order a b ms_a ms_b delta [Q1,Q3] wins AB BA halves peak_a_KiB peak_b_KiB")
        for key, rows in sorted(groups.items()):
            name, _, order, _, _ = key
            scale = self.cases[name].samples[order][2] * 1e6
            print(
                *key,
                summarize([(x / scale, y / scale, f) for x, y, f, _, _ in rows]),
                max(r[3] for r in rows),
                max(r[4] for r in rows),
            )

    def cli(self, default):
        import argparse

        parser = argparse.ArgumentParser()
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--run", type=Path)
        mode.add_argument("--report", type=Path)
        mode.add_argument("--check", action="store_true")
        mode.add_argument("--sanitize", action="store_true")
        mode.add_argument("--inspect", action="store_true")
        args = parser.parse_args()
        if not __debug__:
            parser.error("keep assertions")
        if args.run and args.run.exists():
            parser.error("choose a new output directory")
        if args.run or args.check or args.sanitize or args.inspect:
            with tempfile.TemporaryDirectory() as working:
                paths, builds = self.prepare(Path(working), args.sanitize, args.inspect)
                if args.run:
                    self.run(args.run, paths, builds)
        if not (args.sanitize or args.check or args.inspect):
            self.report(args.run or args.report or default)


@dataclass
class Case:
    kernels: dict
    samples: dict
    pairs: tuple
    verify: object
