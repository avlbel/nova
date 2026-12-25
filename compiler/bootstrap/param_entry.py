"""Unaffected error path? Check entry to the Nova pass and Python registration."""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

import bind_check
import guard_cases
import param_host
import param_outside
from syntax01 import Parser
import verify

CHILD = """
import json, sys
from member_values import Members
from tree_adapter import Parser, Error

register = Members.register
def track(*args):
    calls.append(args[1])
    return register(*args)

Members.register = track
for line in sys.stdin:
    calls = []
    try:
        Parser(json.loads(line)).parse()
    except Error as err:
        assert err.code == "E_B4" and not calls
        print(err.pos)
    else:
        assert calls == ["Job"]
        print("registered")
"""


def check(root, cc):
    folder = root / cc
    param_host.build(folder, cc)
    code = (folder / "parser.c").read_bytes()
    meta = json.loads((param_outside.BASE / "param-results/host.json").read_text())
    assert sha256(code).hexdigest() == meta["builds"]["new-" + cc]["parser.c"]
    # Modify a temporary test translation unit only, never the installed parser.
    marked, count = re.subn(rb"^void fn_receiver_lists\([^;\n]*\) \{",
                            lambda m: m[0] + b"\n    exit(91);", code, flags=re.M)
    assert count == 1
    (folder / "lexer.c").write_bytes(marked)
    exe = folder / "test"
    sp.run([cc, *verify.FLAGS, "-I", folder, verify.HERE / "bind_probe.c", "-o", exe],
           check=True, timeout=90)
    texts = list(guard_cases.excluded())
    size = len(texts)
    outside_if, outside_while, inside_if, inside_while = param_outside.inputs().values()
    assert texts[0].encode() == outside_if and texts[-1].encode() == outside_while
    texts.extend([inside_if.decode(), inside_while.decode()])
    data = "".join(json.dumps(s) + "\n" for s in texts)
    p = sp.run([sys.executable, "-S", "-c", CHILD], cwd=folder, input=data, text=True,
               capture_output=True, timeout=30)
    assert not p.returncode and not p.stderr, p.stderr
    positions = p.stdout.splitlines()
    assert len(positions) == len(texts)
    for i, source in enumerate(texts):
        items = Parser(source).items
        n = len(items)
        if i < size:
            _, raw = bind_check.execute({cc: exe}, [(source, n, n)])
            (status, at, fields, _), = bind_check.unpack(raw, 1)
            assert status == 24 and not fields and positions[i] == items[at][1]
        else:
            body = source.encode()
            p = sp.run([exe], input=bind_check.REQ.pack(len(body), n, n) + body,
                       capture_output=True, timeout=30)
            assert p.returncode == 91 and not p.stdout and not p.stderr
            assert positions[i] == "registered"
    print(cc, size, "early", positions[0], positions[size-1], "reached", len(texts)-size)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        for compiler in ("gcc", "clang"):
            check(Path(work), compiler)
