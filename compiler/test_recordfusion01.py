"""Checked fusion of record filters with grouped sums."""

import os
import random
import struct
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from nova01 import Compiler

HERE = Path(__file__).parent / "versus_c/flights"
TEXT = (HERE / "staged.nova").read_text()
DRIVER = r"""
#include <assert.h>
int main(void) {
    S_Flight rows[512];
    size_t n;
    while (fread(&n,8,1,stdin)) {
        size_t totals[24]={0};
        assert(n<=512 && fread(rows,sizeof(*rows),n,stdin)==n);
        Array_0_Flight input={.data=rows,.len=n};
        Array_0_usize buckets={.data=totals,.len=24};
        fn_report(&input,&buckets);
        assert(!lanes_Array_0_Flight[0].top && !lanes_Array_0_Flight[0].depth);
        assert(fwrite(totals,8,24,stdout)==24);
    }
}
"""


def build(d, text, enabled, capacity):
    c = Compiler(text, opt_ranges=True, fuse_loops=enabled)
    source = c.build(library=True) + DRIVER
    assert bool(c.info["report"].get("record_fusion")) == enabled
    app = d / str(enabled)
    flags = ["-O3", "-march=native", f"-DNOVA_CAP={capacity}"]
    if os.getenv("LANE_SANITIZE"):
        flags += [
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    sp.run(
        ["cc", *flags, "-x", "c", "-", "-o", app], text=True, input=source, check=True
    )
    return app


def execute(app, cases):
    data = b"".join(
        struct.pack("=Q", len(case))
        + b"".join(struct.pack("=QQ", *row) for row in case)
        for case in cases
    )
    r = sp.run([app], input=data, check=False, capture_output=True, timeout=10)
    return r.returncode, r.stdout, r.stderr


class RecordFusion(unittest.TestCase):
    def compare(self, text, cases, traps=(), cap=512):
        expected = b""
        for rows in cases:
            groups = [0] * 24
            for key, amount in rows:
                if amount >= 1000:
                    groups[key] += amount
            expected += struct.pack("=24Q", *groups)
        with tempfile.TemporaryDirectory() as tmp:
            apps = [build(Path(tmp), text, flag, cap) for flag in (False, True)]
            for app in apps:
                self.assertEqual(execute(app, cases), (0, expected, b""))
            for rows, reason in traps:
                ref = execute(apps[0], [rows])
                self.assertLess(ref[0], 0)
                self.assertIn(reason, ref[2])
                self.assertEqual(execute(apps[1], [rows]), ref)

    def test_records(self):
        rng = random.Random(541)
        cases = [[], [(23, 1000), (23, 1001), (42, 999)], [(0, 1000)] * 512]
        cases += [
            [(rng.randrange(24), rng.randrange(2500)) for _ in range(n)]
            for n in range(70)
        ]
        self.compare(TEXT, cases)
        before, after = TEXT.split("var j:")
        self.compare(before + "var j:" + after.replace("flight", "other"), cases)

    def test_traps(self):
        big = 2**64 - 1
        self.compare(
            TEXT,
            [[(22, big)]],
            [
                ([(24, 1000)], b"index out of range"),
                ([(0, big), (0, 1000)], b"overflow"),
            ],
        )

    def test_capacity_before_group_bounds(self):
        self.compare(
            TEXT,
            [[(0, 1), (24, 2), (2, 1234)]],
            [
                ([(24, 1000), (1, 1000), (1, 1000)], b"stack capacity"),
                ([(24, 1000), (1, 1), (1, 1)], b"index out of range"),
            ],
            cap=2,
        )

    def test_other_schema(self):
        text = (
            TEXT.replace("Flight", "Event")
            .replace("hour: usize", "hour: usize\n    severity: i32")
            .replace("miles: usize", "miles: i32")
            .replace("flight.miles >= 1000", "flight.severity < 3")
            .replace("Array<usize>", "Array<i32>")
        )
        probe = """
        int main(void) {
            S_Event data[]={{0, 3, 10}, {1, 0, -7}, {1, 2, 4}, {9, 8, 999}};
            int32_t result[]={3,4};
            Array_0_Event rows={.data=data,.len=4};
            Array_0_i32 groups={.data=result,.len=2};
            fn_report(&rows,&groups);
            return result[0]!=3 || result[1]!=1;
        }
        """
        c = Compiler(text, fuse_loops=True)
        code = c.build(library=True)
        self.assertTrue(c.info["report"]["record_fusion"])
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "events"
            sp.run(
                ["cc", "-O3", "-x", "c", "-", "-o", app],
                text=True,
                input=code + probe,
                check=True,
            )
            sp.run([app], check=True)

    def test_declines(self):
        for old, new in (
            ("i = i + 1", "i = i + 2"),
            ("j = j + 1", "j = j + 2"),
            ("selected[j]", "selected[0]"),
            ("flight.miles >= 1000", "flight.miles + 1 >= 1000"),
            (" + flight.miles", " + j"),
            ("totals[flight.hour] =", "totals[0] ="),
            ("selected.push(flight)", "selected.push(flight)\nselected.push(flight)"),
            ("j = j + 1", "j = j + 1\ntotals[0] = 0"),
        ):
            c = Compiler(TEXT.replace(old, new), fuse_loops=True)
            c.build(library=True)
            self.assertNotIn("record_fusion", c.info["report"])
