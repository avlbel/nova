"""Audit entry boundaries on x86-64 by re-building the exact measured programs."""

import argparse
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.pipeline.entry import HERE, suite
from versus_c.residue.kernels import build, disassembly
from versus_c.calls.measure import read


def inspect(root=None, study=suite, selected=None, forced=()):
    if root:
        study().replay(root)
        records = {(r["case"], r["tool"], r["mode"]): r for r in read(root / "builds.csv")}
    for key, k in study().programs():
        name, tool, mode = key
        if mode == "c" or (selected is not None and mode not in selected):
            continue
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "build"
            meta = build(folder, tool, k)
            if root:
                assert all(records[key][f] == meta[f] for f in ("binary", "payload", "assembly")), (
                    key
                )
            exe = folder / "app"
            visible = sp.check_output(["nm", "-g", exe], text=True)
            assert re.search(r" T fn_run$", visible, re.M)
            body = disassembly(exe, "batch")
            calls = re.findall(r"(?:jmp|call)\s+\w+ <(fn_run[^>]*)>", body)
            if mode.startswith("force") or mode in forced:
                assert not calls, key
            if mode.startswith("prevent"):
                assert calls, key
            ops = set(re.findall(r"\b(vp(?:add|mul|and|sub|sr|sl)\w+)", body))
            print(
                name,
                tool,
                mode,
                ",".join(calls) or "local",
                len(body.splitlines()),
                ",".join(sorted(ops)) or "-",
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--match", action="store_true")
    p.add_argument("--joined", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.joined:
        from versus_c.pipeline import joined

        inspect(
            HERE / "joined" if args.match else None,
            joined.suite,
            joined.MODES,
            set(joined.MODES) - {"base"},
        )
    else:
        inspect(HERE / "entry" if args.match else None)
