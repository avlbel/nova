"""Static backing storage of actual executables, including all BSS symbols."""

import csv
import subprocess as sp
import tempfile
from pathlib import Path

from bench import CASES, HERE, Compiler, expected, nova


def measure(d, out):
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["case", "planned", "lanes", "text_bytes", "data_bytes", "bss_bytes"])
    for case in CASES:
        for enabled in (False, True):
            c = Compiler(nova(case), opt_ranges=True, static_lanes=enabled)
            code = c.build()
            lanes = (
                c.info["main"]["static_lanes"]["peak"]
                if enabled
                else c.lanes["Array<i32>"]
            )
            app = d / "app"
            sp.run(
                [
                    "cc",
                    "-O3",
                    "-march=native",
                    "-DNOVA_STATIC_STACKS",
                    "-x",
                    "c",
                    "-",
                    "-o",
                    app,
                ],
                text=True,
                input=code,
                check=True,
            )
            assert sp.run([app], check=False).returncode == expected(case, [5]) % 256
            sizes = (
                sp.check_output(["size", "-B", app], text=True).splitlines()[-1].split()
            )
            w.writerow([case, int(enabled), lanes, *sizes[:3]])


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        (HERE / "footprint.csv").open("w", newline="") as stream,
    ):
        measure(Path(tmp), stream)
