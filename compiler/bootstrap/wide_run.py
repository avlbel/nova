"""Run long conditionals and observe traps after mutation, once per C body."""

from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import resource
import signal
import tempfile

import snapshot_programs as base
import snapshot_run
from compiler01 import Compiler
from ir01 import optimize

WIDTH = 512


def cases():
    guard = " && ".join(f"let v{i}=jobs[h]" for i in range(WIDTH))
    for kind in ("if", "while"):
        yield kind, base.main(base.SETUP + f"""
{kind} {guard} {{
    jobs.delete(h)
    if v0.cost != 41 || v{WIDTH - 1}.cost != 41 {{return 1}}
    if jobs.has(h) {{return 2}}
    return 0
}}
if jobs.has(h) {{return 3}}
"""), ""
    yield "skip", base.main(base.SETUP + f"""
if {guard} && let miss=jobs[none] && let bad=jobs[jobs.find(2)]{{return 1}}
"""), ""
    yield "invalid", base.main(base.SETUP + f"""
if {guard} {{
    jobs.delete(h)
    jobs.read(h)
    jobs.find(2)
}}
"""), "12:5: Nova trap: invalid entity handle"
    for name, expr, trap in (
        ("left", "(i < a.len && shrink(&mut a)) && a[i] > 0", "index out of range"),
        ("right", "i < a.len && (shrink(&mut a) && a[i] > 0)", "index out of range"),
        ("recheck", "i < a.len && shrink(&mut a) && i < a.len && a[i] > 0", ""),
    ):
        src = base.main(base.SETUP + f"""
var a=Array<usize>()
a.push(3)
let i: usize=0
if {guard} && ({expr}){{return 1}}
if a.len != 0 {{return 2}}
""") + """
fn shrink(a:&mut Array<usize>)->bool{
    a.truncate(0)
    return true
}
"""
        site = f"13:{src.splitlines()[12].index('a[i]') + 1}"
        yield name, src, (site + ": Nova trap: " + trap) if trap else ""


def run(root):
    counts, digest = Counter(), sha256()
    for name, doc, trap in cases():
        expected = (-signal.SIGABRT, b"", (trap + "\n").encode()) if trap else (0, b"", b"")
        for mode in ("plain", "ir", "raw"):
            c = Compiler(doc) if mode == "plain" else optimize(
                doc, library=False, normalize=mode == "ir"
            )[0]
            code = c.build(False).encode()
            digest.update(sha256(code).digest())
            for cc, san in product(("gcc", "clang"), (False, True)):
                actual = snapshot_run.execute(root, code, cc, False, san)
                assert actual == expected, (name, mode, cc, san, actual, expected)
                counts["trap" if trap else "ok"] += 1
        print(name, trap or "ok", flush=True)
    assert counts == {"trap": 36, "ok": 48}
    print(dict(sorted(counts.items())), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
