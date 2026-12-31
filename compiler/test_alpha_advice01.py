"""Check the exact A4 rejection before and after the optional A9 advice pass."""
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent
LAB = HERE / "alpha/advice"
BUILD = LAB / "build.sh"


class Advice(unittest.TestCase):
    def test_existing(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            out = path / "existing"
            out.symlink_to("missing")
            p = sp.run(["bash", BUILD, "--cc", "gcc", path, out], capture_output=True, timeout=10)
            self.assertEqual((p.returncode, p.stdout), (2, b""))
            self.assertIn(b"usage:", p.stderr)
            self.assertTrue(out.is_symlink())
            self.assertEqual(list(path.iterdir()), [out])

    @unittest.skipUnless(shutil.which("gcc") or shutil.which("clang"), "C compiler required")
    def test_advice(self):
        cc = "gcc" if shutil.which("gcc") else "clang"
        with TemporaryDirectory() as temp:
            work = Path(temp)
            owner, out = work / "owner", work / "two checks"
            sp.run(["bash", HERE / "bootstrap/build_b4.sh", "--profile", "owner",
                    "--cc", cc, owner], check=True, capture_output=True, timeout=240)
            sp.run(["bash", BUILD, "--cc", cc, owner, out], cwd=work, check=True,
                   capture_output=True, timeout=180)
            src = (LAB.parent / "library/submissions/08-1.nova").read_bytes()
            latest = src.replace(b", out)", b", &mut out)")
            for text, offsets in (
                (src, [947, 990, 1033]), (src.replace(b", out)", b", &mut out)", 1), [995, 1038]),
                (latest, []), (src.ljust(131058), []), (src + b"\xff", []),
                (src.replace(b"fn feed", b"fn wrong"), []),
                (src + b"\nfn bad() -> usize { return bad_name }\n", []),
            ):
                old, new = [sp.run([out / name], input=text, capture_output=True, timeout=10)
                            for name in ("check", "suggest")]
                self.assertEqual(old.returncode, 0 if text == latest else 2)
                self.assertEqual((new.returncode, old.stdout, new.stdout), (old.returncode, b"", b""))
                if not offsets:
                    self.assertEqual(new.stderr, old.stderr)
                    continue
                hint = json.loads(new.stderr)
                self.assertEqual(hint.pop("suggest"), dict(at=offsets, insert="&mut ", checked=True))
                self.assertEqual(hint, json.loads(old.stderr))
                for start in reversed(offsets):
                    text = text[:start] + b"&mut " + text[start:]
                self.assertEqual(text, latest)


if __name__ == "__main__":
    unittest.main()
