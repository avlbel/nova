"""Verify the opt-in A2 command against library emission and independent A1 outputs."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from verify import CLI, HERE, exercise, run


def cli_units(commands, name):
    host = (HERE.parent/"stream01.h").read_bytes()
    path = HERE/(name+".nova")
    for mode in ("plain", "opt-ranges", "opt-ir"):
        flags = [] if mode == "plain" else ["--"+mode]
        library = [sys.executable, "-BS", CLI, "--library", path, *flags]
        source = run([*library,"--emit-c"]) + b"\n" + host
        summary = run([*library,"--inspect"])
        for command in commands:
            profile = [*command, "--stream", path, *flags]
            assert not run([*profile, "--check"])
            assert run([*profile, "--inspect"]) == summary
            assert run([*profile, "--emit-c"]) == source
        yield mode, source


def compare_diagnostics(commands):
    for text, pos in [
        ("// α\nstruct X { k: usize }\nstruct State { v: X }", "3:1"),
        ("struct State { x: bool }\nfn start() -> State { return State { x: true } }\n"
         "fn feed(s: State, b: &mut Array<usize>, c: &mut Array<usize>) -> State {return s}", "3:1")
    ]:
        with TemporaryDirectory() as work:
            path = Path(work)/"bad.nova"
            path.write_text(text, encoding="utf-8")
            results = set()
            for command in commands:
                p = sp.run([*command, "--stream", "--emit-c", "--diagnostics=json", path],
                           capture_output=True, timeout=30)
                assert p.returncode == 1 and not p.stdout
                error = json.loads(p.stderr)
                assert error["code"] == "E_STREAM" and error["pos"] == pos, error
                results.add(p.stderr)
            assert len(results) == 1


def verify(commands):
    compare_diagnostics(commands)
    baseline = [json.loads(row) for row in (HERE/"checks.jsonl").read_text().splitlines()]
    for name in ("wc","crlf","fault"):
        for mode, source in cli_units(commands, name):
            rows = list(exercise(name, "python" if mode == "plain" else mode, source))
            if mode == "plain":
                assert rows == [r for r in baseline if r["program"]==name and r["frontend"]=="python"]
            for row in rows:
                print(json.dumps(row,sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    p = ArgumentParser()
    p.add_argument("--cli", action="append", type=Path, default=[], help="extra Python Nova CLI")
    p.add_argument("--installed", action="append", type=Path, default=[], help="extra installed command")
    args = p.parse_args()
    verify([[sys.executable, "-BS", c] for c in [CLI,*args.cli]] + [[c.absolute()] for c in args.installed])
