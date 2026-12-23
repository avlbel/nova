"""Recheck the independently supported subset as one complete library."""

from pathlib import Path
import tempfile

import scalar_check as audit


def extract(src):
    ref = audit.bind_ref.Reference(src)
    expected = audit.Expected(src)
    assert not expected.status
    lines = src.splitlines(keepends=True)
    for h, row in zip(ref.tree.heads, expected.rows, strict=True):
        if row[0] != 1:
            continue
        first, end = [int(ref.items[i - 1][1].split(":")[0]) for i in (h[0], h[-1])]
        assert lines[first - 1].startswith("fn ") and lines[end - 1].rstrip().endswith(
            "}"
        )
        yield ref.items[h[0]][0], "".join(lines[first - 1 : end])


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    src = audit.program()
    names, functions = zip(*extract(src))
    library = "\n".join(functions)
    print("subset", len(names), *names)
    expected = audit.Expected(library)
    assert len(names) == len(expected.rows) and all(r[0] == 1 for r in expected.rows)
    assert expected.atoms == audit.Expected(src).atoms
    with tempfile.TemporaryDirectory() as work:
        runners = audit.base.names_check.build(
            Path(work), False, False, audit.program, "scalar_probe.c"
        )
        check = audit.Audit(runners)
        check.add(library, True)
        check.report("extracted")
        assert check.stats["ok"] == 1 and check.stats["atoms"] == len(expected.atoms)


if __name__ == "__main__":
    main()
