"""Reversible file replies, without the optional tokenizer or a compiler."""
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from trials.readpacks import reader


LIMIT = 1 << 20
COMMON = "    let значение = xs[i] % 12345\r\n".encode() * 64


class ReaderTests(unittest.TestCase):
    def round_trip(self, files):
        full = reader.plain(files)
        chosen = reader.encode(files)
        self.assertLessEqual(len(chosen), len(full))
        for wire in (full, chosen):
            self.assertIsInstance(wire, bytes)
            wire.decode("utf-8")
            self.assertEqual(reader.decode(wire), files)
        return full, chosen

    def test_exact_bytes_and_order(self):
        edges = [b"", b"\n", b"\r", b"\r\n\n", b"\xef\xbb\xbf\t@a", b"@*\n@ab\n@",
                 b"\\@a\n\\\\\n\x00", "🙂\u2028\n\tа\r\nконец".encode()]
        path = 'имя\n@*\r\t"\\\x1b.nova'
        for text in edges:
            self.round_trip([(path, text)])
        self.round_trip([(path, text) for text in edges])
        self.round_trip([("новый", COMMON + text) for text in reversed(edges)])

    def test_partial_match_and_unambiguous_header(self):
        same = COMMON+b"left\n"+COMMON
        files = [("a\u0085\u2028\u2029\u202e", same), ("b", same),
                 ("c", COMMON+b"right\n"+COMMON)]
        full, grouped = self.round_trip(files)
        self.assertLess(len(grouped), len(full))
        self.assertIn(b"\n@ab\n", grouped)
        self.assertTrue(grouped.partition(b"\n")[0].isascii())

    def test_mixed_groups(self):
        rng = random.Random(201810)
        parts = (b"", b"\n", b"\r", b"@", b"@a\n", b"\\", b"\t", "λ".encode())
        for n in range(1, 9):
            for _ in range(5):
                files = [(str(i), b"".join(rng.choices(parts, k=rng.randrange(24))))
                         for i in range(n)]
                self.round_trip(files)

    def test_count_is_strict_and_includes_full_reply(self):
        files = [("file one", COMMON), ("file two", COMMON)]
        full, grouped = self.round_trip(files)
        self.assertLess(len(grouped), len(full))
        for cost, expected in ((99, grouped), (100, full), (101, full)):
            scores = {full.decode(): 100, grouped.decode(): cost}
            self.assertEqual(reader.encode(files, count=scores.__getitem__), expected)

    def test_limits_in_bytes(self):
        large = ("x", b"x" * (LIMIT-2))
        self.round_trip([large, ("y", "ё".encode())])
        self.round_trip([("a", b"\n" * 65537), ("b", b"\n" * 65536)])
        invalid = [[], [("a", b"")] * 9, [("", b"x")], [("x\0y", b"")],
                   [("\ud800", b"")], [("x", b"\xff")], [large, ("y", "ё!".encode())]]
        for files in invalid:
            for encode in (reader.plain, reader.encode):
                with self.assertRaises(ValueError):
                    encode(files)

    def test_malformed_or_truncated(self):
        for bad in (b"", b"\xff", b"garbage\n@*\ntext\n"):
            with self.assertRaises(ValueError):
                reader.decode(bad)
        for reply in self.round_trip([("a", COMMON), ("b", COMMON)]):
            for cut in (1, len(reply)//2, len(reply)-1):
                with self.assertRaises(ValueError):
                    reader.decode(reply[:cut])

    def test_bad_labels_and_lengths(self):
        for wire in (b'[]\n', b'[["a",true]]\na\nx', b'[["a",-1]]\na\n',
                     b'[["a",0]]\nb\n', b'[["a",1]]\na\n\xff',
                     b'[["a",0],["b",0]]\na\n\na\n',
                     b'[["a",0],["b",0]]\na\n\nb\n!',
                     b'[["a",1]]\na\nxyz',
                     b'['*2000+b'\n'):
            with self.assertRaises(ValueError):
                reader.decode(wire)
        pair = reader.encode([("a", COMMON), ("b", COMMON)])
        for marker in (b"@ba\n", b"@c\n", b"@a\n", b"@aa\n"):
            with self.assertRaises(ValueError):
                reader.decode(pair.replace(b"@*\n", marker, 1))


class ReaderCLI(unittest.TestCase):
    def invoke(self, cwd, *args):
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        return subprocess.run([sys.executable, "-BS", Path(reader.__file__).resolve(), *args],
                              env=env, cwd=cwd, capture_output=True, timeout=15)

    def test_other_directory(self):
        with tempfile.TemporaryDirectory() as root:
            files = [("--bytes", COMMON), ("два слова", COMMON+b"end"), ("--bytes", COMMON)]
            for path, data in files:
                Path(root, path).write_bytes(data)
            for flags, encode in (([], reader.encode), (["--bytes"], reader.encode),
                                  (["--plain"], reader.plain)):
                proc = self.invoke(root, *flags, "--", *(k for k, _ in files))
                self.assertEqual((proc.returncode, proc.stderr), (0, b""))
                self.assertEqual(proc.stdout, encode(files))
                self.assertEqual(reader.decode(proc.stdout), files)

    def test_no_partial_output(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "ok").write_bytes(COMMON)
            Path(root, "bad").write_bytes(b"\xff")
            Path(root, "big").write_bytes(b"x" * LIMIT)
            for args in ([], ["ok"]*9, ["ok", "missing"], ["ok", "bad"], ["ok", "."],
                         ["ok", "big"]):
                proc = self.invoke(root, "--", *args)
                self.assertNotEqual(proc.returncode, 0)
                self.assertTrue(proc.stderr)
                self.assertEqual(proc.stdout, b"")


if __name__ == "__main__":
    unittest.main()
