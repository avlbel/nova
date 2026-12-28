"""A private generator can drop full comment lines without moving code tokens."""
from pathlib import Path
import subprocess as sp
import tempfile
from unittest import TestCase

from syntax01 import Parser
from test_bootstrap_expr01 import LIB


class PackOwner(TestCase):
    def collect(self, root, profile):
        out = root / (profile + " sources")
        out.mkdir()
        script = 'source "./${1}_sources.sh"; "${1}_sources" "$2"'
        sp.run(["bash", "-euc", script, "collect", profile, out], cwd=LIB, check=True, timeout=15)
        return out

    def test_owner(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            owner = self.collect(root, "owner")
            raw = (owner / "owner-raw.nova").read_bytes()
            packed = (owner / "generator.nova").read_bytes()
            self.assertLess(len(packed), len(raw))
            self.assertLessEqual(len(packed), 131072)
            expected = b"".join(b"\n" if row.lstrip(b" \t").startswith(b"//") else row
                                for row in raw.splitlines(keepends=True))
            self.assertEqual(packed, expected)

            def tokens(data):
                # Empty comment lines can change the column of synthetic newlines only.
                return [(t, pos.split(":")[0] if t == "\n" else pos)
                        for t, pos in Parser(data.decode()).items]

            self.assertEqual(tokens(packed), tokens(raw))
            counter = self.collect(root, "counter")
            self.assertEqual((owner / "check.nova").read_bytes(), (counter / "check.nova").read_bytes())
            self.assertIn(b"//", (owner / "check.nova").read_bytes())
            self.assertNotEqual(packed, (counter / "generator.nova").read_bytes())

    def test_lexical_boundary(self):
        with tempfile.TemporaryDirectory() as work:
            source, out = Path(work) / "in", Path(work) / "out"
            code = b'  let path="//data" // keep this too\n'
            raw = b"//x\n \t//y\n\n" + code
            source.write_bytes(raw)
            sp.run(["bash", "-euc", 'source ./pack_owner.sh; pack_owner "$1" "$2"',
                    "pack", source, out], cwd=LIB, check=True, timeout=10)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(out.read_bytes(), b"\n\n\n" + code)
