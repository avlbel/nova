"""The first two owner modules with existing multi-language, checked drivers."""

from argparse import ArgumentParser
from dataclasses import dataclass
from functools import partial
import os
from pathlib import Path
import subprocess as sp
import tempfile

import calibrate
from ir_check import emit_flags
import keys
from mixed import Case, HERE, PEERS, Study
from versus_c.calls.measure import read
from versus_c.residue.kernels import digest

TOOLS = ("gcc", "clang")
PAIRS = (("c", "c"), ("base", "base"), ("owner", "owner"))
PAIRS += tuple(("c", m) for m in ("two", "base", "ir", "owner", *PEERS))
PAIRS += tuple((m, "owner") for m in ("base", "ir", "two"))


@dataclass(frozen=True)
class Nova:
    path: Path
    bridge: str
    mode: str
    kit: Path

    @property
    def text(self):
        return self.path.read_text()

    def generate(self):
        if self.mode == "owner":
            code = sp.check_output(["bash", self.kit / "c11.sh", "--diagnostics=json"],
                                   input=self.text, text=True, timeout=30, env={"PATH": os.environ["PATH"]})
        else:
            assert self.mode in ("base", "ir")
            code = emit_flags(self.path, ["--opt-ir"] if self.mode == "ir" else [])
        return code + self.bridge


def suite(kits):
    for kit in kits:
        sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=kit, check=True)
    cases = {}
    for case in ("sensor", "stream"):
        if case == "sensor":
            path = HERE / "sensor.nova"
            previous = calibrate.apps(1009)
            sample = partial(calibrate.sample, 1009)
            verify = partial(calibrate.verify, 1009)
            bridge = keys.BRIDGE.replace("fn_summary", "fn_calibrate")
        else:
            path = HERE.parent / "stream/work.nova"
            previous = keys.kernels(0)
            sample = partial(keys.batch, simple=0)
            verify = partial(keys.check, 0)
            bridge = keys.BRIDGE
        assert path.read_text() == previous["base"].text
        apps = {name: previous[name] for name in ("c", "two", *PEERS)}
        for mode in ("base", "ir", "owner"):
            apps[mode] = Nova(path, bridge, mode, kits[0])
        code = apps["owner"].generate()
        assert code == Nova(path, bridge, "owner", kits[1]).generate()
        assert "open_owner(0," in code and "leave_frame(&owner.frame)" in code
        samples = {
            f"{n}-{tag}": (*sample(n, order), reps)
            for n, reps in keys.SIZES.items()
            for order, tag in enumerate(keys.ORDERS)
        }
        cases[case] = Case(apps, samples, PAIRS, verify)
    study = Study(cases, 312027, 64, keys.DRIVER)
    assert sum(1 for _ in study.schedule()) == 43008
    return study


def match(root, rows):
    recorded = read(root / "builds.csv")
    for old, new in zip(recorded, rows, strict=True):
        assert old.keys() == new.keys()
        for k in old.keys() - {"ns"}:
            assert old[k] == str(new[k]), (old["case"], old["tool"], old["mode"], k)
    print("matched", len(rows))


def negative(study, root):
    # Link the unmodified files. Write each intentionally broken input to a fresh directory.
    for file, field in (("inputs.csv", "inputs"), ("timing.csv", "flip")):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for name in ("inputs.csv", "env.json", "timing.csv", "builds.csv"):
                if name != file:
                    (folder / name).symlink_to((root / name).resolve())
            data = (root / file).read_text().splitlines(keepends=True)
            index = data[0].strip().split(",").index(field)
            row = data[1].split(",")
            row[index] = ("1" if row[index][0] == "0" else "0") + row[index][1:]
            data[1] = ",".join(row)
            (folder / file).write_text("".join(data))
            try:
                study.replay(folder)
            except AssertionError:
                print("rejected", file, field)
            else:
                raise AssertionError("altered row accepted")


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=2)
    action = opt.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--inspect", action="store_true")
    action.add_argument("--run", type=Path)
    action.add_argument("--match", type=Path)
    action.add_argument("--report", type=Path)
    args = opt.parse_args()
    if args.run and args.run.exists():
        opt.error("choose a new output directory")
    os.environ.update(GOFLAGS="-trimpath", GOMAXPROCS="2")
    kits = [p.resolve() for p in args.kits]
    study = suite(kits)
    if args.report:
        study.report(args.report)
        return
    with tempfile.TemporaryDirectory() as work:
        paths, builds = study.prepare(Path(work), args.sanitize, args.inspect)
        assert len(paths) == len(builds) == (28 if args.sanitize else 36)
        if args.sanitize:
            for path in paths.values():
                data = path.read_bytes()
                assert b"__asan_" in data and b"__ubsan_" in data
        if args.run:
            study.run(args.run, paths, builds)
            with (args.run / "kits.txt").open("x") as dest:
                for cc, kit in zip(TOOLS, kits, strict=True):
                    print(cc, digest((kit / "SHA256SUMS").read_bytes()), file=dest)
        if args.match:
            match(args.match, builds)
            kit_ids = [f"{cc} {digest((p / 'SHA256SUMS').read_bytes())}" for cc, p in zip(TOOLS, kits)]
            assert (args.match / "kits.txt").read_text().splitlines() == kit_ids
            study.replay(args.match)
            negative(study, args.match)


if __name__ == "__main__":
    main()
