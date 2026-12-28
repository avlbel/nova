"""Preserve private B4 check diagnostics when using two allocation phases."""
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import sys
from unittest import TestCase, skipUnless
from test_bootstrap_expr01 import LIB


class CheckSplit(TestCase):
    def test_driver_splice(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for name in ("split_body.c", "native_check_driver.c", "check_split_sources.sh"):
                shutil.copyfile(LIB/name, folder/name)
            for name, marker in (
                ("split_body.c", "S_Step step = fn_profile_begin("),
                ("split_body.c", "RELEASE(codes);"),
                ("split_body.c", "RELEASE(answers);"),
                ("native_check_driver.c", "int status = fn_profile_accept("),
                ("native_check_driver.c", "RELEASE(info);"),
            ):
                with self.subTest(marker=marker):
                    original = (LIB/name).read_text()
                    self.assertEqual(original.count(marker), 1)
                    line, = [s for s in original.splitlines(keepends=True) if marker in s]
                    for n in (0, 1, 2):
                        (folder/name).write_text(original.replace(line, n*line))
                        p = sp.run(["bash","-euc","source ./check_split_sources.sh; check_split_driver"],
                                   cwd=folder, capture_output=True, timeout=10)
                        self.assertEqual(p.returncode, 0 if n == 1 else 2)
                        if n == 1:
                            self.assertNotIn(b"fn_profile_steps", p.stdout)
                            self.assertNotIn(b"fn_emit_module", p.stdout)
                            self.assertEqual(p.stdout.count(b"fn_profile_finish("), 1)
                            self.assertEqual(p.stdout.count(b"RELEASE("), 17)
                    (folder/name).write_text(original)

    @skipUnless(shutil.which("gcc") and shutil.which("clang"), "isolated B4 path needs both C compilers")
    def test_refusals_on_both_sides(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            kit = folder/"owner-gcc"
            sp.run(["bash","build_b4.sh","--profile","owner","--with-series","--cc","gcc",kit],
                   cwd=LIB, check=True, capture_output=True, timeout=240)
            extra = folder/"new checks"
            extra.mkdir()
            p = sp.run([sys.executable,"-BS","-c",r"""
import check_split as trial
from check_split_verify import TEXTS, probe
from pathlib import Path
import sys
root,kits = map(Path,sys.argv[1:])
trial.TAGS = ("owner-gcc",)
trial.build(root,kits)
inputs = [root/str(i) for i in range(len(TEXTS))]
for path,src in zip(inputs,TEXTS,strict=True):
    path.write_bytes(src)
for variant in "ab":
    probe(root/"owner-gcc"/variant,inputs)
""",extra,folder],cwd=LIB,capture_output=True,timeout=160)
            self.assertEqual(p.returncode,0,p.stderr)

    def test_timing_and_rss_boundaries(self):
        p = sp.run([sys.executable,"-BS","-c",r"""
from check_split_cost import assess, rounds

def check(name, ab=110, ba=110, control=105, rss=1100):
    key = "check-series", name, "owner-gcc"
    n = rounds(*key[:2])
    def rows(x,y):
        return [("AB",100,x,1000,rss), ("BA",100,y,1000,rss)] * (n//2)
    samples = {(*key,"split"):rows(ab,ba), (*key,"control"):rows(control,control)}
    return assess(key,samples)[-1]

assert check("repeat") == "pass"
assert check("repeat",ab=109,ba=111) == "BA"
assert check("repeat",control=106) == "noise"
assert check("repeat",rss=1101) == "RSS_ratio"
assert check("repeat",rss=0) == "missing_RSS"
assert check("small1",ab=500100,ba=500100,rss=0) == "pass"
assert check("small1",ab=500101,ba=500101) == "ms"
"""],cwd=LIB,capture_output=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr)
