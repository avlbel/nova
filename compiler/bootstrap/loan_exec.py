"""Cross-check executable B5 loan programs, including state after the first trap."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import resource
import signal
from struct import Struct
import subprocess as sp
import tempfile

from fixed_admission import Compiler, matrix

HERE = Path(__file__).resolve().parent
LIMIT = 2**64 - 1
VALUES = (0, 1, 7, LIMIT // 2, LIMIT - 1, LIMIT)
CELLS = Struct("=7Q")
ABORT = -signal.SIGABRT


def shape(index, src):
    # Decode the row number independently of the generator's conflict rule.
    fields, dest = divmod(index, 3)
    a, b, c = fields >> 5, (fields >> 3) & 1, (fields >> 1) & 1
    write = bool(fields & 4)

    def arg(root, bit):
        return ("&mut " if fields & bit else "&") + "xy"[root]

    fun = "next" if write else "get"
    call = f"join({arg(a, 16)},{fun}({arg(b, 4)}),{arg(c, 1)})"
    assert src.splitlines()[10] == ("return ", "x[0].n=", "y[0].n=")[dest] + call
    return a, b, c, write, dest


class Trap(Exception):
    pass


def cells(x, y):
    return CELLS.pack(81, x, 82, 83, y, 84, 85)


def oracle(form, nx, ny, x, y):
    a, b, c, write, dest = form
    length, data = (nx, ny), [x, y]

    def read(which, site):
        if not length[which]:
            raise Trap(site, "index out of range")
        return data[which]

    def add(m, n, site):
        if m + n > LIMIT:
            raise Trap(site, "overflow")
        return m + n

    try:
        if write:
            data[b] = add(read(b, "4:12"), 1, "4:12")
        mid = read(b, "5:12" if write else "2:38")
        partial = add(read(a, "8:12"), mid, "8:12")
        result = add(partial, read(c, "8:21"), "8:12")
        if dest:
            read(dest - 1, "11:1")
            data[dest - 1] = result
        return 0, f"{result}\n".encode(), b"", cells(*data)
    except Trap as err:
        site, reason = err.args
        return ABORT, b"", f"{site}: Nova trap: {reason}\n".encode(), cells(*data)


def invoke(exe, state, nx, ny, x, y):
    state.seek(0)
    state.write(cells(x, y))
    state.seek(0)
    run = sp.run([exe, str(nx), str(ny)], stdin=state, capture_output=True, timeout=15)
    state.seek(0)
    return run.returncode, run.stdout, run.stderr, state.read()


def compile_one(folder, flags, source):
    src, exe = folder / "test.c", folder / "test"
    src.write_bytes(source + b"\n" + (HERE / "loan_exec.h").read_bytes())
    sp.run([*flags, src, "-o", exe], check=True, timeout=60)
    return exe


def controls(root, flags, source, form, state):
    # x[0] = join(&x, next(&mut y), &x). The y write precedes the failed read of x.
    sample = (0, 1, 0, 7)
    expected = oracle(form, *sample)
    assert expected == (
        ABORT,
        b"",
        b"8:12: Nova trap: index out of range\n",
        cells(0, 8),
    )
    lost = invoke(compile_one(root, flags + ["-DLOSE_WRITE"], source), state, *sample)
    assert lost[:3] == expected[:3] and lost[3] == cells(0, 7), lost
    early = invoke(compile_one(root, flags + ["-DEARLY_LHS"], source), state, *sample)
    assert early == (ABORT, b"", b"11:1: Nova trap: index out of range\n", cells(0, 7))
    print("both controls detected", flush=True)


def quick_samples():
    # The four cases were selected from a separate model. Check the fixture
    # against both the actual source and the original oracle before executing C.
    modules = list(matrix())
    cases = json.loads((HERE / "diagnostic-results/loan-controls.json").read_text())
    selected = {}
    for case in cases:
        index = case["matrix_id"]
        label, src = modules[index]
        assert (
            label == "ok" and sha256(src.encode()).hexdigest() == case["source_sha256"]
        )
        sample = (*case["length"], *map(int, case["first"]))
        assert all(n in range(3) for n in sample[:2])
        assert all(n in VALUES for n in sample[2:])
        expected = case["expected"]
        result = (
            expected["status"],
            expected["stdout"].encode(),
            expected["stderr"].encode(),
            cells(*map(int, expected["first"])),
        )
        assert oracle(shape(index, src), *sample) == result, (index, sample)
        samples = selected.setdefault(index, [])
        assert sample not in samples
        samples.append(sample)
    assert len(cases) == 4 and len(selected) == 2
    return selected


def audit(work, args, state):
    flags = [args.cc, "-std=c11", "-O2", "-pedantic-errors"]
    if args.sanitize:
        flags.extend(
            [
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
                "-fno-omit-frame-pointer",
                "-no-pie",
            ]
        )
        resource_dir = os.getenv("CLANG_SAN_RESOURCE")
        if args.cc == "clang" and resource_dir:
            flags.extend(["-resource-dir", resource_dir])
    counts = Counter()
    digest = sha256()
    modules = changed = tested = 0
    control = False
    selection = quick_samples() if args.quick else None
    for index, (label, src) in enumerate(matrix()):
        if label != "ok" or (selection is not None and index not in selection):
            continue
        form = shape(index, src)
        target = form == (0, 1, 0, True, 1) and "join(&x,next(&mut y),&x)" in src
        if args.smoke and not target:
            continue
        raw = src.encode()
        standard = Compiler(src).build(library=True).encode()
        p = sp.run(
            ["bash", args.kit / "c11.sh", "--diagnostics=json"],
            input=raw,
            capture_output=True,
            timeout=30,
        )
        assert not p.returncode and not p.stderr and p.stdout, (index, p.stderr)
        if target:
            controls(work, flags, p.stdout, form, state)
            control = True
        exes = []
        for folder, source in zip(
            ("nova", "python"), (p.stdout, standard), strict=True
        ):
            (work / folder).mkdir(exist_ok=True)
            exes.append(compile_one(work / folder, flags, source))
        modules += 1
        digest.update(sha256(raw).digest())
        inputs = (
            selection[index]
            if selection is not None
            else product(range(3), range(3), VALUES, VALUES)
        )
        for sample in inputs:
            expected = oracle(form, *sample)
            for exe in exes:
                actual = invoke(exe, state, *sample)
                assert actual == expected, (
                    index,
                    exe.parent.name,
                    sample,
                    expected,
                    actual,
                )
            status, out, err, memory = expected
            if status and memory != cells(*sample[2:]):
                changed += 1
            counts[err.decode().strip() or "ok"] += 1
            digest.update(out + err + memory)
            tested += 1
        if modules % 10 == 0:
            print("modules", modules, "inputs", tested, flush=True)
    if selection is not None:
        assert (modules, tested, changed, counts["ok"]) == (2, 4, 1, 1)
    else:
        assert control and modules == (1 if args.smoke else 78)
        assert tested == modules * 324 and changed > 0
    print(
        "loans",
        args.cc,
        "san" if args.sanitize else "ordinary",
        modules,
        "inputs",
        tested,
        "runs",
        2 * tested,
        "stores before trap",
        changed,
    )
    print(dict(sorted(counts.items())))
    print("sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kit", type=Path)
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument(
        "--quick", action="store_true", help="four pinned inputs from two modules"
    )
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with (
        tempfile.TemporaryDirectory() as work,
        tempfile.TemporaryFile(buffering=0) as state,
    ):
        audit(Path(work), opt.parse_args(), state)
