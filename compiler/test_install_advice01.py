"""Opt-in A10 kit. Check integrity before reading the proposal. Leave A4 unchanged."""
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent
LAB = HERE / "alpha"
BUILD = LAB / "install_stream.sh"


class InstalledAdvice(unittest.TestCase):
    def test_usage(self):
        for args in (["--with-advice"], ["--cc", "gcc", "--with-advice"],
                     ["--cc", "gcc", "--with-advice", "owner"],
                     ["--cc", "gcc", "--with-advice", "owner", ""],
                     ["--cc", "gcc", "--other", "owner", "new"]):
            p = sp.run(["bash", BUILD, *args], capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertIn(b"--with-advice", p.stderr)

    @unittest.skipUnless(shutil.which("gcc") or shutil.which("clang"), "C compiler required")
    def test_option(self):
        cc = "gcc" if shutil.which("gcc") else "clang"
        with TemporaryDirectory() as temp:
            path = Path(temp)
            owner, out = path / "owner", path / "advice kit"
            sp.run(["bash", HERE / "bootstrap/build_b4.sh", "--profile", "owner",
                    "--cc", cc, owner], capture_output=True, check=True, timeout=240)
            command = ["bash", BUILD, "--cc", cc, "--with-advice", owner, out]
            sp.run(command, cwd=path, capture_output=True, check=True, timeout=180)
            dest = path / "kit α"
            out.rename(dest)
            owner.rename(path / "detached")
            cli = dest / "bin/nova-stream"
            extra = dest / "bin/nova-suggest"
            source = (LAB / "advice/loan.nova").read_bytes()
            p = sp.run([extra, "-"], input=source, cwd=path, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            doc = json.loads(p.stderr)
            edit = doc.pop("suggest")
            self.assertEqual(edit, {"checked": True, "at": [296], "insert": "&mut "})
            edited = source[:296] + b"&mut " + source[296:]
            sp.run([extra, "-"], input=edited, capture_output=True, check=True, timeout=10)
            # Changing the additional file must leave the original checker usable.
            (dest / "lib/suggest").write_bytes(b"")
            p = sp.run([extra, "-"], input=source, capture_output=True, timeout=10)
            self.assertTrue(p.returncode)
            self.assertFalse(p.stdout)
            self.assertNotIn(b'"suggest":', p.stderr)
            p = sp.run([cli, "--check", "-"], input=source, capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertEqual(json.loads(p.stderr), doc)
            sp.run([cli, "--check", "-"], input=edited, capture_output=True, check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
