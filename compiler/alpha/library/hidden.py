"""Evaluate the reviewed modules against the A5 hidden answers on both paths."""
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from play import digest, seats, unit
from ledger import read, verified
from judge import build, data, run, trial

MATRIX = [("gcc", False, 4096, 358), ("clang", False, 4096, 112),
          ("gcc", True, 4096, 112), ("clang", True, 4096, 112),
          ("gcc", False, 17, 85), ("gcc", False, 1, 85)]


def entries():
    items = {}
    for seat, group in verified():
        task = seats()[seat][0]
        for row in group[1:]:
            key = task, row["module"]
            known = items.setdefault(key, row)
            assert known["answer"].startswith("Принято.") == row["answer"].startswith("Принято.")
            assert unit(read(known), known["use"]) == unit(read(row), row["use"])
    return items


def evaluate(task, a3, a4):
    examples = list(data(task, True))
    small = [e for e in examples if len(e[1]) <= 8193]
    for (name, sha), row in entries().items():
        if task != name:
            continue
        tests = []
        result = dict(task=task, file=row["file"], module=sha, checks=tests,
                      accepted=row["answer"].startswith("Принято."), correct=False)
        if result["accepted"]:
            stage = "module"
            try:
                with TemporaryDirectory() as work:
                    path = Path(work) / "client.nova"
                    exe = Path(work) / "client"
                    path.write_bytes(unit(read(row), row["use"]))
                    assert digest(path.read_bytes()) == sha
                    for tag, tool in (("A4", [a4]), ("A3", [a3, "--stream"])):
                        stage = tag + "/check"
                        assert not run([*tool, "--check", path])
                        stage = tag + "/emit"
                        c = run([*tool, "--emit-c", path])
                        for cc, san, block, expected in MATRIX:
                            stage = f"{tag}/{cc}/{san}/{block}"
                            extra = [] if block == 4096 else [f"-DNOVA_STREAM_BLOCK={block}"]
                            build(exe, c, cc, san, extra)
                            response = trial(exe, examples if block == 4096 else small,
                                             all_inputs=expected == 358)
                            tests.append(dict(backend=tag, c11=digest(c), cc=cc, san=san,
                                              block=block, result=response))
                            if tag == "A4" and expected == 358:
                                result["elf"] = digest(exe.read_bytes())
                            if isinstance(response, int):
                                assert response == expected
                result["correct"] = all(isinstance(t["result"], int) for t in tests)
            except (AssertionError, sp.TimeoutExpired) as e:
                result["failure"] = [stage, type(e).__name__]
        yield result


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (3, 4):
        raise SystemExit("python3 -BS hidden.py NOVA NOVA_STREAM [N|W]")
    for name in sys.argv[3] if len(sys.argv) == 4 else "NW":
        assert name in "NW"
        for row in evaluate(name, Path(sys.argv[1]).absolute(), Path(sys.argv[2]).absolute()):
            print(json.dumps(row, sort_keys=True), flush=True)
