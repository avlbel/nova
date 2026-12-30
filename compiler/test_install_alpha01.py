"""Local installation must not depend on the checkout after publication."""
from pathlib import Path
import os
import shutil
import stat
import subprocess as sp
import sys
import tempfile
import unittest


COMPILER = Path(__file__).resolve().parent
INSTALLER = COMPILER.parent / "scripts/install_alpha.py"


class InstallAlphaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.dest = self.work / "моя Nova"
        self.env = dict(os.environ, HOME=tmp.name, TMPDIR=tmp.name)

    def invoke(self, *, status=1, script=INSTALLER, env=None):
        proc = sp.run([sys.executable, "-EBS", script, self.dest.name],
                      cwd=self.work, env=env or self.env, capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, status, proc.stderr)
        self.assertNotIn(b"Traceback", proc.stderr)
        if status:
            self.assertIn(b"install_alpha", proc.stderr)
            self.assertEqual(proc.stdout, b"")

    def test_existing_targets_are_untouched(self):
        self.dest.mkdir()
        self.invoke()
        self.assertEqual(list(self.dest.iterdir()), [])
        mark = self.dest / "keep"
        mark.write_bytes(b"untouched")
        self.invoke()
        self.assertEqual(mark.read_bytes(), b"untouched")
        mark.unlink()
        self.dest.rmdir()
        self.dest.write_bytes(b"file")
        self.invoke()
        self.assertEqual(self.dest.read_bytes(), b"file")
        self.dest.unlink()
        self.dest.symlink_to("broken")
        self.invoke()
        self.assertEqual(os.readlink(self.dest), "broken")
        self.assertEqual(list(self.work.iterdir()), [self.dest])

    def test_missing_toolchain_leaves_no_kit(self):
        limited = self.work / "tools"
        limited.mkdir()
        (limited / "python3").symlink_to(sys.executable)
        (limited / "readlink").symlink_to(shutil.which("readlink"))
        self.invoke(env=dict(self.env, PATH=str(limited)))
        self.assertEqual(list(self.work.iterdir()), [limited])

    def test_failed_second_build_leaves_no_kit(self):
        # The first binary exists when the second invocation of cc fails.
        driver = self.work / "cc"
        stamp = self.work / "called"
        driver.write_text('#!/bin/sh\nif test -f "$STAMP"; then exit 7; fi\n'
                          'touch "$STAMP"\nexec "$HOST_CC" "$@"\n')
        driver.chmod(0o700)
        env = dict(self.env, STAMP=str(stamp), HOST_CC=shutil.which("cc"),
                   PATH=str(self.work)+os.pathsep+self.env["PATH"])
        self.invoke(env=env)
        self.assertEqual(set(self.work.iterdir()), {driver, stamp})

    def test_missing_sources_leave_no_kit(self):
        scripts = self.work / "scripts"
        scripts.mkdir()
        script = scripts / INSTALLER.name
        shutil.copyfile(INSTALLER, script)
        self.invoke(script=script)
        self.assertEqual(list(self.work.iterdir()), [scripts])

    def test_contents_and_relocation(self):
        self.invoke(status=0)
        launcher = self.dest / "bin/nova"
        lib = self.dest / "lib/nova"
        expected = {p.name for p in COMPILER.glob("*.py")
                    if not p.name.startswith("test") and p.name != "native01.py"}
        expected.update(p.name for p in COMPILER.glob("*.h"))
        expected.update("llvm_backend01/" + p.name
                        for p in (COMPILER / "llvm_backend01").glob("*.py"))
        self.assertEqual(expected, {p.relative_to(lib).as_posix()
                                    for p in lib.rglob("*") if p.is_file()})
        for name in expected:
            self.assertEqual((lib / name).read_bytes(), (COMPILER / name).read_bytes())
        self.assertEqual([p for p in self.dest.rglob("*")
                          if p.is_file() and p.stat().st_mode & stat.S_IXUSR], [launcher])
        moved = self.work / "new name"
        self.dest.rename(moved)
        link = self.work / "invoke"
        link.symlink_to("new name/bin/nova")
        env = dict(self.env, PATH=str(self.work)+os.pathsep+self.env["PATH"])
        sp.run(["invoke", "--stream", "new name/examples/crlf.nova", "-o", "filter"],
               cwd=self.work, env=env, check=True, timeout=30)
        proc = sp.run(["./filter"], cwd=self.work, env=env, check=True, timeout=10,
                      input=b"\r\n\x00\xff\r", capture_output=True)
        self.assertEqual((proc.stdout, proc.stderr), (b"\n\x00\xff\r", b""))
        sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"],
               cwd=moved, env=env, check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
