"""Time the explicit JSON-line driver against direct invocations of each build."""

from argparse import ArgumentParser
import csv
import json
import os
from pathlib import Path
import platform
import resource
import subprocess as sp
import tempfile

import pipe_lab as lab
import pipe_time as base

SEED, ROUNDS, SIZES = 29624, 24, (8, 16, 32)
REF = lab.HERE / "pipe-results" / "host.json"
SCRIPTS = ("edits.py", "series.py")


def client():
    # Keep the exact historical meter for fresh and change only the pipe
    # command and the expected response framing in the temporary translation unit.
    old = lab.CLIENT.read_text()
    old_cmd = '"pipe_child.py", NULL'
    assert old.count(old_cmd) == 1
    old = old.replace(old_cmd, '"edits.py", "sample.nova", NULL')
    a = old.index("    char header[80];", old.index("static void exchange("))
    b = old.index("\n}", a)
    return (old[:a] + """    Bytes line = r->out;
    while (line.len) assert(receive(p.output, &line, line.len));""" + old[b:]).encode()


def scripts():
    hashes = {name: lab.digest((lab.HERE / name).read_bytes()) for name in SCRIPTS}
    hashes["client"] = lab.digest(client())
    hashes["reference"] = lab.digest(REF.read_bytes())
    return hashes


def expected(case, reply):
    text, flags, code = case
    mode = flags[0][2:]
    request = (mode, *(s for s in flags[1:] if s != "--compact-json"))
    status, out, err = reply
    obj = {"status": status, "stdout": None, "stderr": None}
    if out:
        obj["stdout"] = json.loads(out) if mode == "inspect" else out
    if err:
        obj["stderr"] = json.loads(err)
    line = json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n"
    return lab.record((text, request, code), (status, line.encode(), b""))


def payloads(cases, answers):
    fresh = base.packets(cases, answers)
    data = {}
    for key in lab.KEYS:
        rows = [expected(case, answer) for case, answer in zip(cases, answers[key], strict=True)]
        for trace, indices in lab.TRACES.items():
            for n in SIZES:
                data[trace, n, key, "pipe"] = lab.packet(rows, indices[:n])
                data[trace, n, key, "fresh"] = fresh[trace, n, key]
    return data


def prepare():
    old, cases = lab.corpus()
    ref = json.loads(REF.read_text())
    assert old["builds"] == ref["builds"] and lab.TRACES == ref["traces"]
    assert ref["sources"] == base.sources(cases)
    return old, cases, ref["answers"]


def build(root, sanitize=False, cc="gcc"):
    src = root / "client.c"
    src.write_bytes(client())
    flags = ["-O2", "-Wall", "-Wextra", "-Werror", "-std=c11"]
    if sanitize:
        flags += ["-no-pie", "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, *flags, src, "-o", root / "meter"], check=True)
    if sanitize:
        syms = sp.check_output(["nm", root / "meter"])
        assert b"__asan_init" in syms and b"__ubsan_handle" in syms


def install(root, key, ref, cases, stock, answers, env):
    actual = lab.install(root, key, ref, cases, stock, env)
    assert lab.response_rows(actual) == answers[key]
    folder = root / key
    (folder / lab.CHILD.name).unlink()
    for name in SCRIPTS:
        (folder / name).write_bytes((lab.HERE / name).read_bytes())
    return actual


def sanitize(root):
    ref, cases, answers = prepare()
    env = dict(os.environ, LC_ALL="C", PYTHONHASHSEED="0", ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1")
    install(root, "python", ref, cases, None, answers, env)
    data = payloads(cases, answers)
    for cc in ("gcc", "clang"):
        build(root, True, cc)
        for trace in lab.TRACES:
            for mode in ("fresh", "pipe"):
                lab.measure(root, env, "python", mode, data[trace, 32, "python", mode])
                print(cc, trace, mode, "ok", flush=True)


def launch(root, folder, rounds):
    assert not folder.exists() and os.sched_getaffinity(0) == {0}
    assert os.environ["PYTHONHASHSEED"] == "0"
    env = dict(os.environ, LC_ALL="C")
    ref, cases, answers = prepare()
    build(root)
    stock = None
    for key in lab.KEYS:
        result = install(root, key, ref, cases, stock, answers, env)
        if key == "python":
            stock = result
    data = payloads(cases, answers)
    revision = sp.check_output(["git", "-C", lab.HERE, "rev-parse", "HEAD"], text=True).strip()
    meta = dict(revision=revision, cpu=[0], seed=SEED, rounds=rounds, scripts=scripts(),
                python=platform.python_version(), machine=platform.machine(),
                system=platform.release(), libc=platform.libc_ver(), sizes=SIZES)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    for (_, _, key, mode), payload in data.items():
        lab.measure(root, env, key, mode, payload)
    with (folder / "run.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(base.HEADER)
        last = None
        for event in base.schedule(rounds, SIZES, SEED):
            order, turn, name, size, key, label = event
            if (order, turn) != last:
                last = order, turn
                stream.flush()
                print(*last, flush=True)
            mode = label.removesuffix("2")
            block = data[name, size, key, mode]
            values = lab.measure(root, env, key, mode, block)
            writer.writerow([*event, *values, lab.digest(block)])


def report(folder, rounds):
    meta = json.loads((folder / "host.json").read_text())
    assert meta["scripts"] == scripts() and meta["sizes"] == list(SIZES)
    assert meta["cpu"] == [0] and meta["seed"] == SEED and meta["rounds"] == rounds
    _, cases, answers = prepare()
    hashes = {k: lab.digest(v) for k, v in payloads(cases, answers).items()}
    points = {}
    with (folder / "run.csv").open() as stream:
        reader = csv.reader(stream)
        assert next(reader) == base.HEADER
        for event, row in zip(base.schedule(rounds, SIZES, SEED), reader, strict=True):
            order, turn, name, size, key, mode, total, first, peak, client_kib, digest = row
            assert event == (order, int(turn), name, int(size), key, mode) and event not in points
            assert digest == hashes[name, int(size), key, mode.removesuffix("2")]
            values = tuple(map(int, (total, first, peak, client_kib)))
            assert values[0] >= values[1] > 0 and values[2] > values[3] > 0
            points[event] = values
    base.summarize(points, rounds, SIZES)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    mode.add_argument("--sanitize", action="store_true")
    opt.add_argument("--pilot", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    rounds = 1 if args.pilot else ROUNDS
    if args.sanitize:
        with tempfile.TemporaryDirectory() as work:
            sanitize(Path(work))
    else:
        if args.new:
            with tempfile.TemporaryDirectory() as work:
                launch(Path(work), args.new, rounds)
        report(args.new or args.match, rounds)
