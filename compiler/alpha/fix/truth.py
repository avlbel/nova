"""Run only the two known targets, independent of any participant text."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from prepare import LAB, QUESTIONS, digest, goal
sys.path.insert(0, str(LAB / "clients"))
from judge import build, data, run, trial

MATRIX = [("gcc", False, 4096, 358), ("clang", False, 4096, 112),
          ("gcc", True, 4096, 112), ("clang", True, 4096, 112),
          ("gcc", False, 17, 85), ("gcc", False, 1, 85)]


def verify(task, a3, a4):
    target = goal(task)
    examples = list(data(task, True))
    small = [e for e in examples if len(e[1]) <= 8193]
    checks = []
    with TemporaryDirectory() as work:
        path = Path(work) / "unit.nova"
        path.write_bytes(target)
        exe = Path(work) / "test"
        for tag, tool in (("A4", [a4]), ("A3", [a3, "--stream"])):
            assert not run([*tool, "--check", path])
            code = run([*tool, "--emit-c", path])
            for cc, san, block, expected in MATRIX:
                extra = [] if block == 4096 else [f"-DNOVA_STREAM_BLOCK={block}"]
                build(exe, code, cc, san, extra)
                count = trial(exe, examples if block == 4096 else small,
                              all_inputs=expected == 358)
                assert count == expected, (task, tag, cc, san, block, count)
                if tag == "A4" and expected == 358:
                    elf = digest(exe.read_bytes())
                checks.append([tag, cc, san, block, count, digest(code)])
    return dict(task=task, module=digest(target), elf=elf, checks=checks)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("python3 -BS truth.py NOVA NOVA_STREAM")
    for item in QUESTIONS:
        result = verify(item, *(Path(x).absolute() for x in sys.argv[1:]))
        print(json.dumps(result, sort_keys=True), flush=True)
