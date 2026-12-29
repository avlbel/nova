"""Flights compiler checks, entry point and private submission judge."""
from argparse import ArgumentParser
from itertools import permutations
import json
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from oracle import OUTPUT, digest, fixtures

HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ.get("NOVA_COMPILER", HERE.parents[3])).resolve(strict=True)
sys.path.insert(0, str(COMPILER))
from compiler01 import Compiler

CC = ("gcc", "clang")
MANUAL = ("branches", "index")
NOVA = ("nested", "early")
SAN = ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
       "-fno-sanitize-recover=all", "-fno-pie"]
FAST = ["-O3", "-march=native"]
CHECK_ENV = dict(os.environ, ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                 UBSAN_OPTIONS="halt_on_error=1")


def emit(text):
    return Compiler(text, opt_ranges=True).build(library=True)


def controls(shift=5):
    versions = {0:"hour", 5:"(hour + 5) % 24"}
    for name in NOVA:
        text = (HERE / (name+".nova")).read_text()
        assert text.count(versions[5]) == 1
        yield name, emit(text.replace(versions[5], versions[shift]))


def compile_c(root, name, cc, c=None, *, san=False, check=False):
    """Compile exactly one driver and one tested unit. Return the executable and costs."""
    assert cc in CC and (c is None) == (name in MANUAL)
    src = HERE / (name + ".c" if c is None else "nova.c")
    if c is not None:
        (root / "solution.h").write_text(c)
    flags = list(SAN if san else FAST)
    if san and cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]

    def run(*cmd):
        begin = monotonic_ns()
        p = sp.run([cc, *cmd], cwd=root, capture_output=True, timeout=60)
        if p.returncode:
            raise RuntimeError(p.stderr.decode(errors="replace")[-2000:])
        return monotonic_ns()-begin

    unit_ns = run("-std=c11", *flags, "-I.", "-c", src, "-o", "unit.o")
    driver_ns = run("-std=c11", *flags, *(["-DCHECK_ROWS"] if check else []),
                    "-c", HERE / "driver.c", "-o", "driver.o")
    if san:
        for obj in ("unit.o","driver.o"):
            syms = sp.check_output(["nm","-u",obj], cwd=root)
            assert b"__asan_report_" in syms and b"__ubsan_handle_" in syms, (obj,syms)
    link_ns = run(*([*flags,"-no-pie"] if san else []), "driver.o", "unit.o", "-o", "exec")
    return root / "exec", dict(unit_ns=unit_ns, driver_ns=driver_ns, link_ns=link_ns)


def verify(exe, shift, *, public=False):
    raw, expected = fixtures(shift, public)
    result = dict(ok=False, cases=len(expected), expected=digest(b"".join(expected)))
    try:
        p = sp.run([exe], input=raw, capture_output=True, timeout=60, env=CHECK_ENV)
    except sp.TimeoutExpired:
        return dict(result, reason="timeout")
    if p.returncode or p.stderr:
        return dict(result, reason=f"status {p.returncode}, stderr bytes {len(p.stderr)}")
    stride = 8+OUTPUT.size
    if len(p.stdout) != stride*len(expected):
        return dict(result, reason="length")
    for i, words in enumerate(expected):
        got = p.stdout[i*stride+8:(i+1)*stride]
        if got != words:
            pos = next(i for i, (a,b) in enumerate(zip(got, words)) if a != b)//8
            return dict(result, reason=f"case {i} word {pos}")
    return dict(result, ok=True)


def assess(c, shift=5, *, cc="gcc", san=False, public=False):
    """c is a complete C source as returned by the assigned Nova parser."""
    if not __debug__:
        raise ValueError("keep assertions")
    with TemporaryDirectory() as work:
        exe, _ = compile_c(Path(work), "nova", cc, c, san=san, check=True)
        return dict(verify(exe, shift, public=public), sha=digest(c.encode()))


def mutants():
    source = (HERE / "nested.nova").read_text()
    for key, old, new in (
        ("low-left", "< 500", "< 499"), ("low-right", "< 500", "< 501"),
        ("high-left", "< 1000", "< 999"), ("high-right", "< 1000", "< 1001"),
        ("hours-sum", "totals[h]", "totals[flight.hour]"),
        ("overwrite", "totals[h] + flight.miles", "flight.miles"),
    ):
        assert old in source
        yield key, emit(source.replace(old, new))
    for bands in permutations(("24", "48", "72")):
        if bands == ("24","48","72"):
            continue
        s = source
        for i, old in enumerate(("24","48","72")):
            s = s.replace(f"h + {old}]", f"h + OFFSET{i}]")
        for i, new in enumerate(bands):
            s = s.replace(f"OFFSET{i}", new)
        yield "bands-" + "-".join(bands), emit(s)


def checks():
    results = {}
    for cc in CC:
        for san in (False,True):
            prefix = f"{cc}-{'san' if san else 'fast'}-"
            for name in MANUAL:
                with TemporaryDirectory() as work:
                    exe, _ = compile_c(Path(work), name, cc, san=san, check=True)
                    results[prefix+name] = verify(exe, 5)
            for shift in (0,5):
                for name, c in controls(shift):
                    key = f"{prefix}{name}-{shift}"
                    results[key] = assess(c, shift, cc=cc, san=san)
    assert all(r["ok"] for r in results.values()), results
    negative = {key:assess(c) for key,c in mutants()}
    assert len(negative) == 11 and all(r.get("reason","").startswith("case ") for r in negative.values())
    return dict(valid=results, rejected=negative)


def external():
    from external.build import names, build
    results = {}
    for cc in CC:
        for name in names:
            for san in ((False,True) if name in ("cpp", "goose") else (False,)):
                with TemporaryDirectory() as work:
                    exe = build(Path(work), name, cc, check=True, san=san)
                    key = f"{cc}-{'san' if san else 'fast'}-{name}"
                    row = results[key] = verify(exe, 5)
                    assert row["ok"], (key, row)
    return results


def main():
    parser = ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("check")
    sub.add_parser("external")
    timing = sub.add_parser("measure")
    timing.add_argument("out", type=Path)
    timing.add_argument("--entries", type=Path)
    timing.add_argument("--external", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.action == "measure":
        from measure import measure
        measure(args.out, args.entries, args.external)
    else:
        results = checks() if args.action == "check" else external()
        print(json.dumps(results, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
