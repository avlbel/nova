"""Compare static x86 instruction shapes, ignoring addresses of constant data."""

from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.factors import suite, HERE
from versus_c.calls.measure import read
from versus_c.residue.kernels import disassembly, digest


def shape(text):
    rows = []
    for line in text.splitlines():
        # objdump splits the byte sequence of a long instruction across lines.
        cols = line.split("\t")
        if len(cols) < 3:
            continue
        op = cols[-1].strip()
        op = re.sub(r"^((?:j\w+|call) +)[0-9a-f]+ <", r"\1<", op)
        # Only the shape, not the contents of referenced data, is compared.
        op = re.sub(r"\[rip[+-]0x[0-9a-f]+\]\s+#.*", "[rip]", op)
        rows.append(" ".join(op.split()))
    assert rows and "ret" in rows
    return rows


def main():
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "factors"
    study = suite()
    study.replay(root)
    with tempfile.TemporaryDirectory() as work:
        paths, builds = study.prepare(Path(work))
        for row, live in zip(read(root / "builds.csv"), builds, strict=True):
            assert all(row[k] == live[k] for k in ("payload", "assembly", "binary"))
            key = tuple(row[k] for k in ("case", "tool", "mode"))
            lines = shape(disassembly(paths[key], "batch"))
            print(
                *key,
                row["address"],
                digest("\n".join(lines).encode())[:16],
                len(lines),
                *(
                    sum(k in line for line in lines)
                    for k in ("ymm", "zmm", "vpsrlq", "vpmul")
                ),
            )


if __name__ == "__main__":
    main()
