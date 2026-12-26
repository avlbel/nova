"""Recheck the C parent under sanitizers and corrupt only scratch copies of a pilot."""

from argparse import ArgumentParser
import contextlib
import io
import json
import os
from pathlib import Path
import resource
import subprocess as sp
import tempfile

import pipe_audit
import pipe_lab as lab
import pipe_time


def instrument(root):
    ref, cases = lab.corpus()
    env = dict(os.environ, PYTHONHASHSEED="0", LC_ALL="C", UBSAN_OPTIONS="halt_on_error=1",
               ASAN_OPTIONS="detect_leaks=1:halt_on_error=1")
    answers = lab.install(root, "python", ref, cases, None, env)
    rows = [lab.record(c, a) for c, a in zip(cases, answers, strict=True)]
    for cc in ("gcc", "clang"):
        extra = []
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            extra = ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        exe = root / "meter"
        sp.run([cc, *extra, "-O1", "-g", "-fno-omit-frame-pointer", "-no-pie",
                "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                "-std=c11", "-Wall", "-Wextra", "-Werror", lab.CLIENT, "-o", exe], check=True)
        syms = sp.check_output(["nm", exe])
        assert b"__asan_init" in syms and b"__ubsan_handle" in syms
        for mode in ("fresh", "pipe"):
            for indices in (range(22), lab.TRACES["large"]):
                lab.measure(root, env, "python", mode, lab.packet(rows, indices))
                print(cc, mode, len(indices), "ok", flush=True)


def check(folder, rounds):
    outputs = []
    for func in (pipe_time.report, pipe_audit.audit):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            func(folder, rounds)
        outputs.append(out.getvalue())
    assert outputs[0] == outputs[1]


def corrupt(root, dest):
    check(root, 1)
    for which in ("drop", "swap", "short_ns", "client", "digest",
                  "change-input", "change-output", "change-program"):
        data = (root / "run.csv").read_text().splitlines()
        head = json.loads((root / "host.json").read_text())
        first = data[1].split(",")
        if which == "drop":
            data.pop()
        elif which == "swap":
            data[2], data[3] = data[3], data[2]
        elif which == "short_ns":
            first[6] = "0"
        elif which == "client":
            first[9] = first[8]
        elif which == "digest":
            first[10] = "0" * 64
        elif which == "change-input":
            head["sources"][0]["args"] = ["--check"]
        elif which == "change-output":
            head["answers"]["gcc"][0][1] = "bad"
        elif which == "change-program":
            head["scripts"]["pipe_child.py"] = "0" * 64
        data[1] = ",".join(first)
        (dest / "run.csv").write_text("\n".join(data) + "\n")
        (dest / "host.json").write_text(json.dumps(head))
        for func in (pipe_time.report, pipe_audit.audit):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    func(dest, 1)
            except (AssertionError, ValueError):
                continue
            raise AssertionError((func, which))
        print("rejected", which, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sanitize", action="store_true")
    mode.add_argument("--corrupt-pilot", type=Path)
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        if args.sanitize:
            instrument(Path(work))
        else:
            corrupt(args.corrupt_pilot, Path(work))
