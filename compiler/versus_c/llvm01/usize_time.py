"""Два запуска уплотнения Array<usize>. Без ключей только сверка архива."""

from argparse import ArgumentParser
import json
import os
from pathlib import Path
import resource
import subprocess as sp
import sys
import tempfile

import runtime
from llvm_backend01.adjacent import supported
from llvm_native import load_library
from verify import cc_flags
from usize_compact import (
    B4, DRIVER, HERE, MODES, NOVA, PAIRS, TASKS, Kernel, change, check, compact,
    faults, invoke, samples, source, verify,
)
import usize_report

SEEDS = (28241, 28242)
ROUNDS = 32
ROOTS = (HERE / "usize_speed", HERE / "usize_repeat")
FILES = ("env.json", "inputs.csv", "builds.csv", "timing.csv", "usize_b4.c")
FLAGS = dict(
    host="gcc", flags=runtime.FLAGS, rust=runtime.RUST,
    standards={"c": "c11", "cpp": "c++20", "goose": "gnu11"},
    goose=["--standalone", "--header", "go.h", "-o", "work.c", "work.goose"],
    link=["-lm", "-ldl", "-lpthread"], pipeline="default<O2>", target="generic",
)


def fingerprint(path):
    return runtime.digest(path.read_bytes())


def manifest(root):
    return "".join(f"{fingerprint(root / f)}  {f}\n" for f in FILES)


def kit_ids(kits):
    return {mode: {name: fingerprint(kit / name)
                   for name in ("check", "emit", "c11.sh", "prefix.h", "SHA256SUMS")}
            for mode, kit in kits.items()}


def check_kits(ids):
    matrix = json.loads((HERE.parents[1] / "bootstrap/array-change/matrix.json").read_text())
    assert set(ids) == set(B4)
    for mode, files in ids.items():
        assert set(files) == {"check", "emit", "c11.sh", "prefix.h", "SHA256SUMS"}
        expected = matrix[mode + "-gcc"]["e0c0p0"]
        assert all(value == expected[name][1] for name, value in files.items())


def generation(kits, tmp):
    """Check kit identity separately, as their C for this loop is identical."""
    assert supported(load_library()), "set NOVA_LLVM_LIB to the absolute path of LLVM 19"
    check_kits(kit_ids(kits))
    sensor = (compact.HERE.parent / "integration/sensor.nova").read_bytes()
    codes = []
    for mode, kit in kits.items():
        sp.run(["sha256sum", "--strict", "--check", "--quiet", "SHA256SUMS"],
               cwd=kit, check=True, timeout=30)
        body = sp.check_output([kit / "emit"], input=sensor, timeout=30)
        assert b"open_owner(" in body and (b"if(t" in body) == (mode == "owner")
        p = sp.run([kit / "check"], input=NOVA.encode(), capture_output=True, timeout=30)
        assert (p.returncode, p.stdout, p.stderr) == (0, b"", b"")
        raw = sp.check_output([kit / "emit"], input=NOVA.encode(), timeout=30)
        code = (kit / "prefix.h").read_bytes() + raw
        assert code == Kernel(NOVA, mode, kit).generate().encode()
        assert b'"truncate","14:5"' in raw and raw.count(b"resize_frame(") == 1
        codes.append(code)
    assert len(codes) == 2 and codes[0] == codes[1]
    # The release path calls the public Python APIs in runtime.build.
    # Check that they agree with the standalone CLI, including the LLVM object.
    cmd = [sys.executable, "-BS", compact.HERE.parents[1] / "nova01.py",
           HERE / "usize_work.nova", "--library"]
    for mode, flags in (("c11", ["--emit-c"]), ("llvm", ["--backend", "llvm", "--emit-llvm"])):
        code = sp.check_output([*cmd, *flags], timeout=30)
        assert code == Kernel(NOVA, mode).generate().encode()
    obj = tmp / "cli.o"
    sp.run([*cmd, "--backend", "llvm", "--object", "-o", obj], check=True, timeout=30)
    return codes[0], fingerprint(obj)


def build(folder, tool, kernel, sanitize, driver):
    row = runtime.build(folder, tool, kernel, sanitize, driver)
    obj = folder / "work.o"
    refs = sp.check_output(["nm", "-u", obj])
    for marker in (b"__asan_report_load", b"__asan_report_store", b"__ubsan_handle_"):
        assert (marker in refs) == sanitize, (folder, marker)
    symbols = sp.check_output(["nm", "-S", "--defined-only", folder / "app"], text=True)
    (symbol,) = [s.split() for s in symbols.splitlines() if s.endswith(" " + row["symbol"])]
    address, size, _, _ = symbol
    go = kernel.mode == "goose"
    return dict(row, object_bytes=obj.stat().st_size, symbol_bytes=int(size, 16),
                address=address, header=fingerprint(folder / "go.h") if go else "")


def verify_all(exe, kernel):
    verify(exe, kernel)
    faults(exe, kernel)


def ir_probe(tmp, cases):
    # This separate copy is never linked into the release benchmarks.
    kernel = Kernel(NOVA, "llvm")
    ir = change(kernel.generate(), ") {\n", ") sanitize_address {\n")
    src, host, exe = tmp / "probe.ll", tmp / "host.c", tmp / "probe"
    src.write_text(ir)
    host.write_bytes(DRIVER)
    sp.run(["clang", "-O2", *cc_flags("clang", True), host, src, "-o", exe],
           check=True, timeout=60)
    body = sp.check_output(["objdump", "-d", "--disassemble=fn_work", exe])
    assert b"__asan_report_load" in body and b"__asan_report_store" in body
    verify_all(exe, kernel)
    for case in cases.values():
        for xs, ys, _ in case.samples.values():
            assert check(exe, xs, 2)[0] == ys
    print("LLVM IR ASan ok")


class Study(runtime.Scalar):
    builder = staticmethod(build)
    invoke = staticmethod(check)

    def metadata(self, cpu):
        env = runtime.environment(cpu)
        for cc in ("gcc", "clang++"):
            env["versions"][cc] = sp.check_output([cc, "--version"], text=True).splitlines()[0]
        env.update(**FLAGS, seed=self.seed, rounds=self.rounds, driver=runtime.digest(DRIVER),
                   llvm=fingerprint(Path(os.environ["NOVA_LLVM_LIB"])), kits=self.kit_ids)
        return env

    def run(self, root, paths, builds):
        # Only the actual scheduled pairs use CLOCK_MONOTONIC.
        self.invoke = invoke
        super().run(root, paths, builds)
        (root / "usize_b4.c").write_bytes(self.b4_code)
        (root / "SHA256SUMS").write_text(manifest(root))

    def replay(self, root):
        assert (root / "SHA256SUMS").read_text() == manifest(root)
        env = json.loads((root / "env.json").read_text())
        assert all(env[k] == v for k, v in FLAGS.items())
        check_kits(env["kits"])
        assert env["kits"]["owner"]["emit"] != env["kits"]["counter"]["emit"]
        assert (root / "usize_b4.c").read_bytes() == self.b4_code
        groups = super().replay(root)
        audit(runtime.read(root / "builds.csv"), self.b4_code)
        assert len(groups) == 594 and sum(map(len, groups.values())) == 19008
        return groups


def suite(seed, kits=None, archive=None, both=False):
    assert seed in SEEDS and (kits is None) != (archive is None)
    if kits is None:
        code = (archive / "usize_b4.c").read_text()
        assert code.count(',"truncate","14:5")') == 1
    else:
        code = None
    kernels = {m: Kernel(source(m), m, (kits or {}).get(m), code if m in B4 else None)
               for m in MODES}
    cases = {}
    for task, fraction in TASKS.items():
        data = dict(samples(fraction, seed))
        if both:
            data.update((f"repeat-{order}", row) for order, row in samples(fraction, SEEDS[1]))
        cases[task] = compact.rk.Case(kernels, data, PAIRS, verify_all)
    study = Study(cases, seed, ROUNDS, DRIVER)
    if code is not None:
        study.b4_code = code.encode()
    return study


def read_study(root):
    seed = json.loads((root / "env.json").read_text())["seed"]
    return suite(seed, archive=root)


def audit(builds, b4_code, llvm_obj=None):
    for row in builds:
        go = row["mode"] == "goose"
        assert row["symbol"] == ("apply" if go else "fn_work")
        assert bool(row["header"]) == go
        for key in ("source", "payload", "obj", "binary", "assembly", "header"):
            if key != "header" or go:
                assert len(bytes.fromhex(row[key])) == 32
        assert int(row["address"], 16) > 0
        assert 0 < int(row["symbol_bytes"]) <= int(row["size"])
        assert int(row["object_bytes"]) > 0
        if row["mode"] in B4:
            assert row["payload"] == runtime.digest(b4_code)
        if row["mode"] == "llvm" and llvm_obj is not None:
            assert row["obj"] == llvm_obj
    for tool in runtime.TOOLCHAINS:
        for mode in MODES:
            rows = [r for r in builds if r["tool"] == tool and r["mode"] == mode]
            if rows:
                assert len(rows) == len(TASKS)
                for k in rows[0].keys() - {"case", "ns"}:
                    assert len({r[k] for r in rows}) == 1, (tool, mode, k)
        assert len({r["binary"] for r in builds if r["tool"] == tool and r["mode"] in B4}) == 1
    for mode in ("llvm", "rust"):
        assert len({r["binary"] for r in builds if r["mode"] == mode}) <= 1


def main():
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--match", type=Path, nargs="+")
    action.add_argument("--data", type=Path, nargs="+")
    action.add_argument("--check", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    parser.add_argument("--kits", type=Path, nargs=2, metavar=("OWNER", "COUNTER"))
    parser.add_argument("--seed", type=int, choices=SEEDS)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    compiling = bool(args.check or args.sanitize or args.new or args.match)
    if not __debug__:
        parser.error("keep assertions")
    if compiling != bool(args.kits) or args.inspect and not compiling:
        parser.error("--kits OWNER COUNTER required only for build actions")
    if bool(args.new) != bool(args.seed) or args.new and args.new.exists():
        parser.error("use --new FRESH_DIRECTORY together with --seed")
    roots = [args.new] if args.new else args.match or args.data or ROOTS
    if compiling:
        if not Path(os.environ.get("NOVA_LLVM_LIB", "")).is_absolute():
            parser.error("set NOVA_LLVM_LIB to the absolute path of LLVM 19")
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        kits = dict(zip(B4, (p.resolve() for p in args.kits), strict=True))
        study = suite(args.seed or SEEDS[0], kits=kits, both=not args.new)
        with tempfile.TemporaryDirectory() as work:
            tmp = Path(work)
            study.b4_code, cli_obj = generation(kits, tmp)
            study.kit_ids = kit_ids(kits)
            paths, builds = study.prepare(tmp, args.sanitize, args.inspect)
            assert len(paths) == len(builds) == (42 if args.sanitize else 54)
            audit(builds, study.b4_code, cli_obj)
            if args.sanitize:
                ir_probe(tmp, study.cases)
            if args.sanitize or args.check:
                return
            if args.new:
                study.run(args.new, paths, builds)
            else:
                for root in roots:
                    assert json.loads((root / "env.json").read_text())["kits"] == study.kit_ids
                    assert (root / "usize_b4.c").read_bytes() == study.b4_code
                    runtime.match(root, builds)
    verdicts = {}
    for root in roots:
        study = read_study(root)
        assert study.seed not in verdicts
        groups = study.replay(root)
        verdicts[study.seed] = usize_report.report(study, root, groups, args.details)
    if len(roots) == 2:
        assert set(verdicts) == set(SEEDS)
        print("both series GCC owner", all(verdicts.values()))


if __name__ == "__main__":
    main()
