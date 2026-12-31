"""Lock both minimum edits, test nonminimal solutions and stage the editor."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from task import LAB, MODES, QUESTIONS, ROOT, apply, card, digest, inspect, seats, transition


def source(task):
    name = "clients" if task == "N" else "library"
    raw = (LAB / name / "submissions/08-1.nova").read_bytes()
    if task == "N":
        assert raw.count(b", &mut out)") == 1
        raw = raw.replace(b", &mut out)", b", out)")
    assert raw.count(b", out)") == (1 if task == "N" else 3)
    return raw


def goal(task):
    return source(task).replace(b", out)", b", &mut out)")


def minimal(task, src):
    return src == goal(task)


def stage(work, cli, stream):
    work.mkdir()
    (work / "logs").mkdir()
    shutil.copyfile(ROOT / "task.py", work / "task.py")
    for path, kit in ((cli, "cli"), (stream, "stream")):
        shutil.copytree(path, work / kit)
    for task in QUESTIONS:
        (work / (task + ".nova")).write_bytes(source(task))


def test(work):
    assert (work / "task.py").read_bytes() == (ROOT / "task.py").read_bytes()
    for task in QUESTIONS:
        src = source(task)
        assert (work / (task + ".nova")).read_bytes() == src
        target = goal(task)
        other = target + b"\n"
        assert minimal(task, target) and not minimal(task, src) and not minimal(task, other)
        errors = {}
        for mode in MODES:
            errors[mode] = json.loads(inspect(src, mode, work))
            assert not inspect(target, mode, work)
            assert not inspect(other, mode, work)
        assert errors["move"]["code"] == "E_MOVE"
        rich = errors["hint"].copy()
        hint = rich.pop("suggest")
        assert rich == errors["body"] and hint["checked"]
        assert apply(src, json.dumps([hint["at"], hint["insert"]])) == target
        assert apply(src, '[", out)",", &mut out)"]') == target
        for bad in ('[[-1],"z"]', '[[2,2],""]', '["absent",""]', '[]', 'not JSON', '{}'):
            assert apply(src, bad) is None
        print(json.dumps(dict(task=task, original=digest(src), target=digest(target),
                              diagnostics=errors), sort_keys=True))
    for seat, (task, i, mode) in seats().items():
        print(seat, task, i, mode, digest(card(seat).encode()))
    # Check that a refusal or a malformed edit consumes a submission.
    seat = next(s for s, (t, _, m) in seats().items() if t == "W" and m == "hint")
    raw = source("W")
    seen = []
    for op, edit in [("start", ""), ("body", ""), ("all", ""), ("put", "[]"),
                     ("put", '[[947],"&mut "]'), ("put", '[", out)",", &mut out)"]')]:
        raw, response, done = transition(seat, seen, raw, op, edit, work)
        seen.append(dict(op=op, done=done))
        assert response and done == (len(seen) == 6)
    assert minimal("W", raw)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (3, 4):
        raise SystemExit("python3 -BS prepare.py CLI_KIT STREAM_KIT [NEW_LIVE_DIRECTORY]")
    with TemporaryDirectory() as tmp:
        path = Path(sys.argv[3]).absolute() if len(sys.argv) == 4 else Path(tmp) / "stage"
        stage(path, *(Path(x).absolute() for x in sys.argv[1:3]))
        test(path)
