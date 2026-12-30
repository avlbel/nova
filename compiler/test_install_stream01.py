"""A user of the installed stream compiler needs no source tree or Python."""
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent
INSTALL = HERE / "alpha/install_stream.sh"


class StreamInstallation(unittest.TestCase):
    def test_existing(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            dest = folder / "old"
            dest.symlink_to("missing")
            p = sp.run(["bash", INSTALL, "--cc", "gcc", folder, dest],
                       capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertTrue(dest.is_symlink())
            self.assertEqual(list(folder.iterdir()), [dest])

    @unittest.skipUnless(shutil.which("gcc") or shutil.which("clang"), "C compiler required")
    def test_install(self):
        cc = "gcc" if shutil.which("gcc") else "clang"
        with TemporaryDirectory() as work:
            root = Path(work)
            owner, dest, moved = root / "owner", root / "kit", root / "папка 1"
            sp.run(["bash", HERE / "bootstrap/build_b4.sh", "--profile", "owner",
                    "--cc", cc, owner], check=True, capture_output=True, timeout=240)
            command = ["bash", INSTALL, "--cc", cc, owner, dest]
            sp.run(command, cwd=root, check=True, capture_output=True, timeout=120)
            self.assertNotEqual(sp.run(command, cwd=root, capture_output=True,
                                       timeout=15).returncode, 0)
            owner.rename(root / "old")
            dest.rename(moved)
            cli = moved / "bin/nova-stream"
            data = (moved / "examples/crlf.nova").read_bytes()
            p = sp.run([cli, "-o", "filter", "-"], cwd=root, capture_output=True,
                       input=data, timeout=30)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
            p = sp.run(["./filter"], cwd=root, capture_output=True, input=b"a\r\nb", timeout=10)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"a\nb", b""))
            for flags, src, code in [(["--emit-c"], data.replace(b"&Array", b"&mut Array"), b"E_STREAM"),
                                     (["--capacity=1", "--emit-c"], data, b"B4_EMIT"),
                                     (["--check"], data.ljust(131073), b"B4_INPUT")]:
                p = sp.run([cli, *flags, "-"], input=src, cwd=root, capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                self.assertIn(code, p.stderr)
            header = moved / "lib/stream01.h"
            header.write_bytes(b"")
            p = sp.run([cli, "--emit-c", "-"], input=data, cwd=root, capture_output=True, timeout=10)
            self.assertTrue(p.returncode)
            self.assertFalse(p.stdout)


if __name__ == "__main__":
    unittest.main()
