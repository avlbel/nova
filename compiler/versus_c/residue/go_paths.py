"""Diagnose Go binary identity across two build directories. No new timings."""

import argparse
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.calls.measure import read, write
from versus_c.residue import ean
from versus_c.residue.kernels import HERE, build, digest, primary, verify


def collect(tmp):
    cases = (
        ("native", primary()["go"], verify),
        ("ean", ean.kernels()["go"], ean.experiment().cases["ean"].verify),
    )
    result = []
    saved = os.environ.get("GOFLAGS")
    try:
        for name, kernel, check in cases:
            measured = [r for r in read(HERE / name / "builds.csv") if r["mode"] == "go"]
            for trim in (False, True):
                os.environ["GOFLAGS"] = "-trimpath" if trim else ""
                for label in ("one", "two"):
                    folder = tmp / f"{name}_{int(trim)}_{label}"
                    r = build(folder, "gcc", kernel)
                    exe = folder / "app"
                    check(exe, kernel)
                    assert len(measured) == 2 and all(
                        r["assembly"] == m["assembly"] for m in measured
                    )
                    sp.run(
                        ["objcopy", "--dump-section", ".text=code.bin", "app", "copy"],
                        cwd=folder,
                        check=True,
                    )
                    result.append(
                        dict(
                            task=name,
                            trim=int(trim),
                            folder=label,
                            directory_present=int(os.fsencode(folder) in exe.read_bytes()),
                            binary=r["binary"],
                            code=digest((folder / "code.bin").read_bytes()),
                            entry=r["assembly"],
                        )
                    )
    finally:
        if saved is not None:
            os.environ["GOFLAGS"] = saved
        else:
            os.environ.pop("GOFLAGS", None)
    return result


def report(rows):
    for a, b in zip(rows[::2], rows[1::2], strict=True):
        assert (a["task"], a["trim"]) == (b["task"], b["trim"])
        print(
            a["task"],
            "trim",
            a["trim"],
            "directories",
            a["directory_present"],
            b["directory_present"],
            "same binary",
            a["binary"] == b["binary"],
            "same .text",
            a["code"] == b["code"],
            "same entry",
            a["entry"] == b["entry"],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.save:
        with tempfile.TemporaryDirectory() as tmp:
            rows = collect(Path(tmp))
            write(args.save, rows)
    else:
        rows = read(HERE / "go_paths.csv")
    report(rows)
