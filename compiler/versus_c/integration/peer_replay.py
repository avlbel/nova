"""Check the first mixed peers separately, including Go's source path."""

import os
from pathlib import Path
import tempfile

from mixed import HERE, PEERS, suite
from versus_c.calls.measure import read
from versus_c.residue.kernels import build


def repeat(tool, kernel, flag):
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work) / "same"
        os.environ["GOFLAGS"] = flag
        row = build(folder, tool, kernel)
        if kernel.mode == "go":
            present = os.fsencode(folder) in (folder / "app").read_bytes()
            print(tool, flag or "default", "source path", present, row["binary"][:12])
            if flag:
                assert not present
        return row


def main():
    saved = {
        (r["case"], r["tool"], r["mode"]): r
        for r in read(HERE / "native/builds.csv")
        if r["mode"] in PEERS
    }
    for key, kernel in suite().programs():
        name, tool, mode = key
        if mode not in PEERS:
            continue
        old = saved.pop(key)
        new = repeat(tool, kernel, "")
        fields = ("payload", "assembly", "size", "address", "symbol", "binary")
        changed = [f for f in fields if old[f] != str(new[f])]
        print(name, tool, mode, "archive differences", changed)
        # Embedded temporary paths can affect the compressed debug size.
        assert not changed or (mode == "go" and set(changed) <= {"size", "binary"})
        if mode == "go":
            other = repeat(tool, kernel, "")
            assert all(
                new[f] == other[f] for f in fields if f not in ("size", "binary")
            )
            a, b = (repeat(tool, kernel, "-trimpath") for _ in range(2))
            assert all(a[f] == b[f] for f in fields)
            assert a["assembly"] == new["assembly"]
    assert not saved


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
