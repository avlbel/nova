"""Cross-check older experimental clients that replace Python module globals."""

import subprocess as sp
import sys
import tempfile
from pathlib import Path

from startup_accept import lay, s, NEW

FILES = (
    "type_study/prototype.py",
    "versus_c/tree_layouts.py",
    "versus_c/compare.py",
    "queue/oracle.py",
    "generalization/oracle.py",
    "generalization/tree.nova",
    "generalization/world.nova",
    "generalization/cache.nova",
)
PROBE = """
import hashlib
import tree_layouts as tree
from type_study import prototype as study

def show(*args):
    print(*args[:-1], hashlib.sha256(args[-1].encode()).hexdigest())

for m in tree.MODES:
    show("tree",m,tree.kernel(m))
for kind in study.DOMAINS:
    for m in study.MODES:
        code,store,guards=study.compile_study(study.source(kind,m),m)
        show(kind,m,sorted(store.items()),guards,code)
"""


def check(tmp, base):
    files = s.files(base)
    for name in FILES:
        files[name] = sp.check_output(
            ["git", "show", f"{base}:compiler/{name}"], cwd=s.ROOT.parent
        ).decode()
    for name, text in files.items():
        dest = tmp / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)
    return sp.check_output(
        [sys.executable, "-S", "-c", PROBE],
        cwd=tmp / "versus_c",
        env={**s.os.environ, "PYTHONHASHSEED": "0", "PYTHONPATH": ""},
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        old = check(Path(work) / "old", lay.BASE)
        new = check(Path(work) / "new", NEW)
        assert old == new and len(new.splitlines()) == 12
        print("matched", len(new.splitlines()), "client outputs")
