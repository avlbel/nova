"""A matched control where the loop metadata survives lowering by Clang."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import input_view as v
from reduce_machine import section, digest, read, build, FLAGS
from mixed import HERE, Case, Study

START = """for(;;){
size_t t2 = v_i;
size_t t3 = (*v_events).len;
bool t4 = t2 < t3;
if(!t4)break;"""


@dataclass(frozen=True)
class Header:
    mode: str
    text: str = v.keys.SIMPLE

    def generate(self):
        old = v.Local(self.text, "view", 251).generate()
        assert old.count(START) == 2
        head = "for(;v_i<(*v_events).len;){"
        return old.replace(START, (v.NO_UNROLL if self.mode == "off" else "") + head, 1)


PAIRS = (
    ("header", "header"),
    ("view", "header"),
    ("header", "off"),
    ("joint", "off"),
    ("joint", "header"),
    ("two", "c_unroll_off"),
    ("c_unroll_off", "off"),
    ("two", "header"),
)


def suite():
    apps = {
        k: a
        for k, a in v.programs(251).items()
        if k in ("joint", "view", "two", "c_unroll_off", "no_unroll")
    }
    apps.update(header=Header("header"), off=Header("off"))
    data = {
        f"{n}-{tag}": (*v.sample(251, n, o), v.keys.SIZES[n])
        for n in (8191, 1000000)
        for o, tag in enumerate(v.keys.ORDERS)
    }
    case = Case(apps, data, PAIRS, partial(v.check, 251))
    return Study({"251": case}, 201257, 32, v.keys.DRIVER)


def inspect(root=None):
    old = {(r["tool"], r["mode"]): r for r in read(root / "builds.csv")} if root else {}
    hashes = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "driver.c"
        path.write_bytes(v.keys.DRIVER)
        for key, k in suite().programs():
            name, tool, mode = key
            folder = Path(tmp) / "_".join(key)
            row = build(folder, tool, k, driver=path)
            if old:
                assert all(
                    row[field] == old[tool, mode][field]
                    for field in ("payload", "binary", "assembly")
                )
            body = section(folder / "work.o")
            hashes[tool, mode] = digest(body)
            print(tool, mode, digest(body)[:16])
            if tool == "clang":
                report = sp.run(
                    [
                        "clang",
                        *FLAGS,
                        "-std=c11",
                        "-Rpass=loop-(unroll|vectorize)",
                        "-c",
                        "work.c",
                        "-o",
                        "remarks.o",
                    ],
                    cwd=folder,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                assert body == section(folder / "remarks.o")
                assert (
                    report.stderr.count(
                        "vectorized loop (vectorization width: 8, interleaved count: 4)"
                    )
                    == 1
                )
                assert report.stderr.count("unrolled loop by a factor of 8") == int(
                    mode in ("view", "no_unroll", "two", "header")
                )
                for line in report.stderr.splitlines():
                    if "remark:" in line:
                        print(line)
    assert (
        hashes["clang", "view"]
        == hashes["clang", "header"]
        == hashes["clang", "no_unroll"]
    )
    for a, b in (("two", "c_unroll_off"), ("header", "off")):
        assert hashes["clang", a] != hashes["clang", b]
        assert hashes["gcc", a] == hashes["gcc", b]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "unroll"
    if "--objects" in sys.argv:
        inspect()
    elif "--match" in sys.argv:
        suite().replay(root)
        inspect(root)
    else:
        suite().cli(root)
