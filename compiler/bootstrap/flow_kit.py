"""Compile the observer through two trusted B4 kits, replay the same probes."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import subprocess as sp
import tempfile

import flow_cases as cases
import flow_check as flow
import flow_edits as edits
import verify as v


def emit(kits, source):
    outputs = []
    for path in kits:
        # Trust the given kit just as one would trust a bootstrap compiler.
        p = sp.run(
            ["bash", path / "c11.sh", "--diagnostics=json"],
            input=source,
            capture_output=True,
            timeout=60,
        )
        assert not p.returncode and not p.stderr and p.stdout, (
            path,
            p.returncode,
            p.stderr[:800],
        )
        outputs.append(p.stdout)
    assert len(outputs) == 2 and outputs[0] == outputs[1]
    return outputs[0]


def build(root, code, probe, sanitize):
    (root / "lexer.c").write_bytes(code)
    runners = {}
    for cc in ("gcc", "clang"):
        flags = v.FLAGS.copy()
        if sanitize:
            flags += [*v.SAN, "-no-pie"]
            if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        runners[cc] = root / cc
        sp.run([cc, *flags, "-I", root, v.HERE / probe, "-o", runners[cc]], check=True)
    return runners


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=2)
    opt.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    src = flow.program().encode()
    code = emit(args.kits, src)
    for name, data in (("nova", src), ("c", code)):
        print(name, len(data), sha256(data).hexdigest(), flush=True)
    with tempfile.TemporaryDirectory() as work:
        runners = build(Path(work), code, "flow_probe.c", args.sanitize)
        print("sanitize", args.sanitize, *runners, flush=True)
        flow.check(runners, cases.expected())
        edits.audit(runners, 100000)
