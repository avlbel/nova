"""An ordinary B4 library must pass an additional opt-in type check for streams."""
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent
BUILD = HERE / "alpha/build_profile.sh"


class StreamProfile(unittest.TestCase):
    def test_bad_arguments(self):
        for args in ([], ["--cc", "cc", "kit", "out"], ["--cc", "gcc", "kit", ""]):
            proc = sp.run(["bash", BUILD, *args], capture_output=True, timeout=10)
            self.assertEqual((proc.returncode, proc.stdout), (2, b""))
            self.assertIn(b"usage:", proc.stderr)

    @unittest.skipUnless(shutil.which("gcc") or shutil.which("clang"), "C compiler required")
    def test_owner_extension(self):
        cc = "gcc" if shutil.which("gcc") else "clang"
        with TemporaryDirectory() as work:
            root = Path(work)
            kit, check = root / "trusted owner", root / "check stream"
            sp.run(["bash", HERE / "bootstrap/build_b4.sh", "--profile", "owner",
                    "--cc", cc, kit], check=True, capture_output=True, timeout=240)
            build = ["bash", BUILD, "--cc", cc, kit, check]
            sp.run(build, cwd=root, check=True, capture_output=True, timeout=120)
            module = (HERE / "alpha/wc.nova").read_bytes()
            wrong = module.replace(b"data: &Array", b"data: &mut Array")
            for data in (module, wrong):
                sp.run([kit / "check"], input=data, capture_output=True, check=True, timeout=10)
            sp.run([check], input=module, capture_output=True, check=True, timeout=10)
            result = sp.run([check], input=wrong, capture_output=True, timeout=10)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            diagnostic = json.loads(result.stderr)
            offset = wrong.index(b"fn feed")
            self.assertEqual((diagnostic["code"], diagnostic["reason"], diagnostic["span"]),
                             ("E_STREAM", "feed", [offset, offset + 2]))
            previous = check.read_bytes()
            self.assertNotEqual(sp.run(build, capture_output=True, timeout=10).returncode, 0)
            self.assertEqual(check.read_bytes(), previous)
            (kit / "SHA256SUMS").write_bytes(b"")
            dest = root / "other"
            bad = sp.run([*build[:-1], dest], capture_output=True, timeout=10)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(set(root.iterdir()), {kit, check})


if __name__ == "__main__":
    unittest.main()
