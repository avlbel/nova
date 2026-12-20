"""Check both the stride adapter and sensitivity of the P3 memory guards."""

from array import array
import os
from pathlib import Path
import signal
import subprocess as sp
import tempfile
import unittest

from versus_c.records import layout
from versus_c.records.extent import batch


class LayoutTests(unittest.TestCase):
    def test_adjustment(self):
        for changed in (False, True):
            kernels = layout.kernels(changed)
            for mode, kernel in kernels.items():
                with self.subTest(mode=mode):
                    text = kernel.generate()
                    if mode in ("c", "wide", *layout.PEERS):
                        self.assertEqual(text.count("stride+i]"), 4)
                        self.assertNotIn("src[stride", text)
                        self.assertNotIn("a[stride", text)
                    else:
                        self.assertEqual(text.count("*stride,.len=n"), 2)
                        self.assertEqual(text.count("data=a+2*n,.len=n"), 1)
                        self.assertIn("data=a,.len=count", text)
        self.assertEqual(len(set(layout.PAIRS)), 76)

    @unittest.skipUnless(Path("/proc/self/status").is_file(), "Linux VmHWM")
    def test_driver(self):
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "app"
            original = layout.kernels(False)["c"].generate()
            hole = "size_t count ="
            for mutation in (
                "",
                "a[0]=0;",
                "a[-1]=0;",
                "a[len]=0;",
                "out[-1]=0;",
                "out[n]=0;",
                "out[stride+n]=0;",
                "out[2*stride+n]=0;",
            ):
                source = original.replace(hole, mutation + hole)
                sp.run(
                    ["cc", "-std=c11", layout.DRIVER, "-x", "c", "-", "-o", exe],
                    input=source,
                    text=True,
                    check=True,
                )
                xs, ys = batch([(123, 32, 7), (0, 0, 2**64 - 1)], 1, False)
                for pos in layout.POINTS if not mutation else ("88",):
                    path = layout.alias(exe, pos)
                    self.assertTrue(path.samefile(exe))
                    if mutation:
                        result = sp.run(
                            [path, "6", "1"],
                            input=array("Q", xs).tobytes(),
                            capture_output=True,
                            cwd=work,
                        )
                        self.assertEqual(result.returncode, -signal.SIGABRT, mutation)
                    else:
                        layout.check_position(path, pos, xs, ys)
                        self.assertEqual(layout.invoke(path, [], 2)[0], [])
                    if path != exe:
                        path.unlink()
            for name in ("app_9_0", "app_8_9", "app_0_8x"):
                path = exe.with_name(name)
                os.symlink(exe.name, path)
                self.assertEqual(sp.run([path, "0", "1"]).returncode, 2)

    def test_reverse_launch(self):
        from versus_c.records.within import Block, compare

        # A takes twice as long in the second launch, B/A stays at 1.5.
        ab = Block(10, 15, 30, 20, 0)
        ba = Block(30, 20, 10, 15, 1)
        self.assertEqual(ab.changes(), (1.5, 1.5))
        self.assertEqual(ab.changes(), ba.changes())
        ratios, parts = compare([[ab, ba, ab, ba]])
        self.assertEqual(ratios, [1.5])
        self.assertEqual(parts, [1.5] * 6)
        self.assertEqual(Block(10, 10, 20, 20, 1).scatter(), (0, 0.75))
