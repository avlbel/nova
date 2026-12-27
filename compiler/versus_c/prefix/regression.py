"""Reproduce the compiler and prefix snapshots at a requested revision."""
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "versus_c/prefix"))
from check import KNOWN, fixture, formula, CASES
from proof import lower
from compiler01 import Compiler
from ir01 import optimize
from syntax01 import Error


def snapshot(text, method, library):
    try:
        if method == "ir":
            out = optimize(text, compact=True, library=library)[0].build(library)
        elif method == "direct":
            out = Compiler(text, compact=True).build(library)
        else:
            c, report = lower(text)
            out = c + json.dumps(report, sort_keys=True)
    except Error as e:
        return ["error", e.code, e.pos, e.message, repr(e.related)]
    return ["ok", len(out.encode()), hashlib.sha256(out.encode()).hexdigest()]


def capture():
    paths = sp.check_output(["git","ls-files","-z","*.nova"]).decode().split("\0")[:-1]
    for path in paths:
        body = Path(path).read_text()
        for mode in ("direct","ir"):
            for library in (False, True):
                yield path,mode,library,snapshot(body, mode, library)
    for k,v in KNOWN.items():
        yield k,"prefix",True,snapshot(v.text, "prefix", True)
    for k,v in CASES.items():
        yield k,"prefix",True,snapshot(formula(v), "prefix", True)
    yield "branch","prefix",True,snapshot(fixture("branch"), "prefix", True)


if __name__ == "__main__":
    for result in capture():
        print(json.dumps(result,ensure_ascii=False,separators=(",",":")),flush=True)
