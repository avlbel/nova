"""Protect record assignment from premature field stores on overlapping inputs."""
import mmap
from pathlib import Path
import struct
import subprocess as sp
import sys
import tempfile
import unittest

from compiler01 import Compiler
from versus_c.snapshot import check


@unittest.skipUnless(sys.platform=="linux" and struct.calcsize("P")==8, "LP64 Linux ABI")
class RecordSnapshot(unittest.TestCase):
    def test_before_commit(self):
        source = (check.HERE/"batch.nova").read_text()
        driver = (check.HERE/"drive.c").read_text()

        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as f:
            def build(text):
                return check.compile_app(Path(work), "cc", Compiler(text).build(True)+driver, [], False)
            f.truncate(check.WORDS.size)
            with mmap.mmap(f.fileno(),check.WORDS.size) as mem:
                self.assertEqual(check.verify(build(source),mem,f.fileno()),45)
                # Same two fields, deliberately exposing the new id before the read.
                broken = source.replace("p[a] = Row { id: 2, leader: p[b].id }",
                                        "p[a].id = 2\n    p[a].leader = p[b].id")
                self.assertNotEqual(broken,source)
                app = build(broken)
                with self.assertRaises(ValueError) as failure:
                    check.verify(app,mem,f.fileno())
                _, case, target, actual = failure.exception.args[0]
                self.assertEqual(case,(0,0,0))
                self.assertEqual(target,(0,"23\n","",(2,23,29,11)))
                self.assertEqual(actual,(0,"2\n","",(2,2,29,11)))

    def test_live_and_absent_leader(self):
        # A saved link can point to an existing actor, never the one being created.
        text = (check.HERE/"store.nova").read_text()
        text = text.replace("key: a", "key: i").replace("world.delete(h)", "")
        text = text.replace("return 77", "return 77 + world.read(h).id")
        main = """
int main(void) {
    if (fn_probe(1,0,0)!=0) return 1;
    if (fn_probe(2,0,0)!=79) return 2;
    if (fn_probe(2,0,1)!=0) return 3;
}
"""
        with tempfile.TemporaryDirectory() as work:
            for compact in (False,True):
                c = Compiler(text, compact=compact)
                code = c.build(True)
                self.assertEqual("compact_store" in c.info["probe"],compact)
                app = check.compile_app(Path(work), "cc", code+main, [], False)
                sp.run([app],check=True)
