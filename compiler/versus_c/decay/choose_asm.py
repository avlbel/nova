"""Recompile the selected kernels and count static conditional jumps on x86-64."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

import choice
import choose_check
import measure
from validate import write_object


def inspect(root, case, kind, version, src):
    obj = root / "work.o"
    if kind == "llvm":
        write_object(src, obj)
    else:
        text = root / "work.c"
        text.write_text(src)
        sp.run([kind, *measure.FLAGS, "-c", text, "-o", obj], check=True)
    _, size = measure.symbol(obj, "fn_apply")
    sp.run(["objcopy", "-O", "binary", "-j", ".text", obj, root / "code"], check=True)
    data = (root / "code").read_bytes()
    lines = sp.check_output(
        ["objdump", "-d", "--no-show-raw-insn", "--disassemble=fn_apply", obj],
        text=True,
    )
    counts = Counter(
        r.split()[1]
        for r in lines.splitlines()
        if len(r.split()) > 1 and r.split()[0].endswith(":") and r.startswith(" ")
    )
    branches = sum(n for k, n in counts.items() if k.startswith("j") and k != "jmp")
    moves = sum(n for k, n in counts.items() if k.startswith(("set", "cmov")))
    print(
        case,
        kind,
        version,
        size,
        branches,
        moves,
        counts["call"],
        sha256(data).hexdigest(),
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        for name, src, _, _ in choose_check.inputs():
            if name in ("edit", "numbered"):
                continue
            for path, pair in choice.checks(src, 1).items():
                for kind in ("llvm",) if path == "llvm" else ("gcc", "clang"):
                    for label, code in zip(("bound", "select"), pair):
                        inspect(Path(work), name, kind, label, code)
