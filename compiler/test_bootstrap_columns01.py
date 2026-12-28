"""Private source packing must preserve trap locations, including line continuations."""
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest import TestCase

from test_bootstrap_expr01 import LIB


class RestoreColumns(TestCase):
    def pack(self, src, script, prefix="columns"):
        with TemporaryDirectory(prefix=prefix) as work:
            folder = Path(work)
            seed = folder/"probe"
            seed.write_text("#!/usr/bin/env bash\nset -eu\n"+script+"\n")
            seed.chmod(0o700)
            raw = folder/"input.nova"
            raw.write_bytes(src)
            return sp.run(["bash","-euc",
                           'source ./column_pack.sh; if column_pack "$1" "$2" "$3"; then exit 0; else exit 2; fi',
                           "test",seed,raw,folder/"stage"],cwd=LIB,capture_output=True,timeout=10)

    def test_selective_whitespace(self):
        src = b"    fn f() {\n\t  x\n    }\n"
        # The token on line 2 appears twice. A tab adds one to the column.
        p = self.pack(src, """read -r header
IFS= read -r line
if [[ $line == x ]]; then n=1; else n=4; fi
printf 'f(a,"%s") + g(b,"%s")\\n' "2:$n" "2:$n" """.strip())
        self.assertEqual((p.returncode,p.stdout,p.stderr),(0,b"fn f() {\n\t  x\n}\n",b""))

    def test_no_partial_output(self):
        raw = b"  x\n"
        # A wrong second column, impossible line, short output, failed command,
        # missing terminator, CR, and unrelated C drift must all stop packing.
        for src,script in [(raw,"echo 'f(a,\"1:1\")'"),
                           (raw,"echo 'f(a,\"2:1\")'"),
                           (raw,"exit 0"),(raw,"echo partial; exit 1"),
                           (b"x","echo ok"),(b"x\r\n","echo ok"),
                           (raw,"cat; echo 'f(a,\"1:1\")'")]:
            with self.subTest(script=script,src=src):
                p = self.pack(src,script)
                self.assertEqual((p.returncode,p.stdout),(2,b""))

    def test_unrecognized_sites(self):
        # A future generator could change just the whitespace or emit integers.
        # probe and packed would agree on a wrong column without a third input.
        for fmt in ('f(a, "1:%s")', 'f(a,"1:%s" )', 'f(a,k(1,%s))'):
            script = """IFS= read -r line
if [[ $line == x ]]; then pos=1; else pos=2; fi
printf '""" + fmt + """\\n' "$pos" """.rstrip()
            for n in (1,131070,131071):
                with self.subTest(fmt=fmt,n=n):
                    p = self.pack(b" "*n+b"x\n",script)
                    self.assertEqual((p.returncode,p.stdout),(2,b""))
                    self.assertIn(b"audit.c",p.stderr)

    def test_oversize_audit(self):
        # The second line is marked, so only line one varies in the audit.
        # Treating a long original as the audit input would exceed the limit.
        src = b" "*131072+b"z\n    x\n"
        p = self.pack(src, """IFS= read -r a
IFS= read -r b
if [[ $a == z && $b == '    x' ]]; then echo 'f(a,"2:5")'
elif [[ $a == z && $b == x ]]; then echo 'f(a,"2:1")'
elif [[ $a == ' z' && $b == x ]]; then echo 'f(a,"2:1")'
else exit 3; fi""",prefix=r"columns \test ")
        self.assertEqual((p.returncode,p.stdout,p.stderr),(0,b"z\n    x\n",b""))
