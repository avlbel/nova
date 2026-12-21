"""Cross-process contrasts, dispatch and guards of a two-interval driver."""

from array import array
from pathlib import Path
import signal
import subprocess as sp
import tempfile
import unittest

from versus_c.records.linked import Block, driver, scatter, suite


class LinkedTests(unittest.TestCase):
    def test_scatter(self):
        # Launch two is twice as slow. Both in-process ratios are 1.5.
        ab = Block(10, 15, 30, 20, 0)
        ba = Block(15, 10, 20, 30, 1)
        self.assertEqual(ab.changes(), ba.changes())
        self.assertEqual(scatter([ab, ba]), (0, 0.6))
        self.assertEqual(scatter([Block(10, 15, 15, 10, 0)]), (0, 0))

    def test_schedule(self):
        study = suite()
        seen = set()
        for row in study.schedule():
            a, b = row["a"], row["b"]
            self.assertEqual(a[:-2], b[:-2])
            self.assertEqual(a[-1], b[-1])
            seen.add((a, b, row["flip"]))
        self.assertEqual(len(seen), 60)

    def test_width_controls(self):
        from versus_c.records.width import suite as width_suite

        study = width_suite()
        self.assertEqual(sum(1 for _ in study.schedule()), 24192)
        for key in ("c", "w", "d", "f"):
            self.assertIn(f"case '{key}':".encode(), study.driver_bytes)
        # One updated record, the rest strictly preserve the original words.
        xs, ys = study.extra_checks()[1]
        n = len(xs) // 3
        self.assertEqual(xs[0] >> 16, 1)
        self.assertEqual(ys[1:n], xs[2 * n + 1 :])
        self.assertIn(2**32, ys[:n])
        self.assertIn(2**64 - 1, ys[:n])
        for i in range(n):
            self.assertEqual((ys[n + i], ys[2 * n + i]), divmod(ys[i], 192))

    @unittest.skipUnless(Path("/proc/self/status").is_file(), "Linux VmHWM")
    def test_dispatch(self):
        # Different initial values and increments make both calls observable.
        code = driver().decode()
        for name, value in (("c", 1), ("shared", 2), ("direct", 3)):
            code += f"""
void {name}_prepare(size_t len,size_t *a,size_t *out) {{
    out[0]={value * 10};
}}
void {name}_batch(size_t len,size_t *a,size_t *out,size_t s) {{
    out[0]+={value};
    out[s]=s;
    out[2*s]=a[1];
    if(a[0]=={value}) out[1]=0;
}}
"""
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "app"
            sp.run(
                ["cc", "-O2", "-std=c11", "-x", "c", "-", "-o", exe],
                input=code.encode(),
                check=True,
            )

            def run(x, y, corrupt=0):
                return sp.run(
                    [exe, "3", "2", x, y],
                    cwd=work,
                    capture_output=True,
                    timeout=10,
                    input=array("Q", [corrupt, 71, 0]).tobytes(),
                )

            for a, x in zip("csd", (13, 26, 39)):
                for b, y in zip("csd", (13, 26, 39)):
                    child = run(a + "8", b + "8")
                    self.assertEqual(child.returncode, 0)
                    self.assertEqual(
                        child.stdout, array("Q", [x, 9, 71, y, 9, 71]).tobytes()
                    )
            # A corrupt second interval must invalidate the whole comparison.
            for x, y, z in (
                ("c8", "d8", 3),
                ("c1", "d1", 1),
                ("x8", "c8", 0),
                ("c8", "d7", 0),
            ):
                self.assertEqual(run(x, y, z).returncode, -signal.SIGABRT)
