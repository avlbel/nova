"""Exhaust every assignment of two ordered fields on three small records."""

from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import host
from module_time import BASE
from wide_check import baseline

CHILD = """
import json, sys
from compiler01 import Compiler, Error
for line in sys.stdin:
    compiler = Compiler(json.loads(line))
    try:
        answer = ["ok", compiler.checked_records()]
    except Error as e:
        answer = [e.code, e.pos, e.message]
    print(json.dumps(answer))
"""


def cases():
    names = ("First", "Second", "Third")
    for fields in product((*names, "i32", "Missing"), repeat=6):
        yield "\n".join(
            f"struct {name}{{left:{fields[2*i]}\nright:{fields[2*i+1]}}}"
            for i, name in enumerate(names)
        )


def run(root):
    baseline(root / "before", BASE)
    host.build(root / "after", None)
    data = "".join(json.dumps(s) + "\n" for s in cases()).encode()
    outputs = []
    for key in ("before", "after"):
        outputs.append(sp.check_output([sys.executable, "-S", "-c", CHILD], cwd=root / key,
                                       input=data, timeout=180))
    counts = Counter()
    for source, old, new in zip(cases(), *(out.splitlines() for out in outputs), strict=True):
        assert old == new, (source, old, new)
        result = json.loads(new)
        if result[0] == "ok":
            assert sorted(result[1]) == ["First", "Second", "Third"]
            counts["ok"] += 1
        else:
            assert result[0] == "E_TYPE"
            counts[result[2]] += 1
    assert sum(counts.values()) == 15625 and len(counts) == 3
    print(dict(sorted(counts.items())), sha256(data).hexdigest(), sha256(outputs[-1]).hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
