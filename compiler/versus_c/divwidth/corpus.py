"""Compare the d384dffa compiler and the two candidates, including compact emits."""
from collections import Counter
import importlib.util
from pathlib import Path
import sys
import tempfile

from prepare import Direct, Compiler, HERE, MODES
sys.path.insert(1, str(HERE.parent/"divcall"))
from same import corpus, issue, git

BASE = "d384dffa4a94793d10745317fdd6ba0b751db8bc"


def old_at(folder):
    for name in ("compiler01.py", "runtime01.h", "strings01.h", "writer01.h", "scan01.h"):
        (folder/name).write_bytes(git("show", BASE+":compiler/"+name))
    spec = importlib.util.spec_from_file_location("before_direct", folder/"compiler01.py")
    old = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = old
    spec.loader.exec_module(old)
    return old.Compiler


def main():
    counts = Counter()
    with tempfile.TemporaryDirectory() as work:
        old = old_at(Path(work))
        for path, text in corpus():
            original = issue(old, text)
            checked = issue(Compiler, text)
            assert checked[:2] == original[:2], path
            counts["error" if checked[2] is None else "ok"] += 1
            previous = None
            for mode in MODES[1:]:
                code, info, out = issue(lambda t: Direct(t, mode), text)
                assert info == checked[1], (mode, path)
                if out is None or not out.groups:
                    assert code == checked[0], (mode, path)
                    continue
                assert code != checked[0]
                for key in ("lanes", "serial", "local_lanes"):
                    assert getattr(out, key) == getattr(checked[2], key)
                assert previous is None or previous == out.groups
                previous = out.groups
                counts[mode] += 1
                counts[mode+"-bodies"] += len(out.groups)
                assert all(len(g["sites"]) == 2 and g["parameter"] == "width" for g in out.groups)
                for k, body in out.done.items():
                    assert (body != checked[2].done[k]) == any(g["function"] == k for g in out.groups)
            if previous:
                print(path, len(previous), previous[0]["sites"])
    assert counts["ok"] == 280 and counts["error"] == 63
    assert counts["lazy"] == counts["guarded"] == 9
    print(dict(counts))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
