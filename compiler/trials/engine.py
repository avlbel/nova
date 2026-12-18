"""Finite black-box observations from Nova 0.1. No hidden examples in this module."""
import os
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from impact.compare import compare, snapshot
from nova01 import Compiler, Error
from trials.tasks import TASKS, source

MAX = 2**64 - 1


def observe(task, edits, probes):
    text = source(task, edits)
    names = list(TASKS[task][1] | TASKS[task][2])
    return run(text, names, probes)


def run(text, names, probes):
    c = Compiler(text)
    if list(c.fns) != names or c.records or any(
        p != {"x": "usize"} or ret != "usize" for _, p, ret, _ in c.fns.values()
    ):
        raise ValueError("fixed signatures required")
    code = c.build(True)
    cases = "".join(f"case {i}: v=fn_{fn}(x); break;" for i, fn in enumerate(names))
    driver = """
#include <stdio.h>
int main(void){
    size_t i,x,v;
    while(scanf("%zu%zu",&i,&x)==2){
        switch(i){ CASES default: return 1; }
        printf("%zu\\n",v);
    }
    return 0;
}
""".replace("CASES", cases)
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "probe"
        sp.run(["cc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
               input=code+driver, text=True, check=True, timeout=8, cwd=d, capture_output=True)
        data = "".join(f"{names.index(fn)} {x}\n" for fn, x, _ in probes)
        proc = sp.run([exe], input=data, text=True, capture_output=True, timeout=5, cwd=d)
        if proc.returncode:
            return {"error": [proc.returncode, proc.stderr.strip()[:200]]}
        values = list(map(int, proc.stdout.splitlines()))
        return {"fail": [[fn, x, want, got] for (fn, x, want), got in zip(probes, values, strict=True)
                         if want != got]}


def feedback(task, edits, extra, review):
    try:
        cases = TASKS[task][3] + list(extra)
        result = observe(task, edits, cases)
        if review:
            result["paths"] = compare(snapshot(source(task, {})), snapshot(source(task, edits)))["review"]
        return result
    except (Error, ValueError, sp.SubprocessError) as err:
        return {"error": str(err) if isinstance(err, ValueError) else type(err).__name__}
