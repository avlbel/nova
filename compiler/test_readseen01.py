"""One previously observed UTF-8 snapshot, no persistent state or tokenizer."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

from trials.readpacks import seen as s
from trials.readpacks import reader, rcs_packet


def digest(data):
    return sha256(data).hexdigest()


def header(tag, data):
    return f"{tag} {len(data)} {digest(data)}\n".encode()


COMMON = "    let строка = 123 // 🙂\r\n".encode()*24
OLD = b"old\n" + COMMON
NEW = b"new\n" + COMMON
OTHER = b"Old\n" + COMMON


def invoke(cwd, *args):
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    return sp.run([sys.executable, "-BS", Path(s.__file__).resolve(), *args],
                  env=env, cwd=cwd, capture_output=True, timeout=10)


class Snapshots(unittest.TestCase):
    def test_exact_bytes(self):
        for data in (b"", b"\0\n", b"a\r\nb", b"no LF", COMMON, rcs_packet.NOTE,
                     "е\u0301\u2028\u0085\0\n".encode(), b"x"*reader.MAX_BYTES):
            self.assertEqual(s.digest(data), digest(data))
            wire = s.snapshot(data)
            self.assertEqual(wire, header("SNAP", data)+data)
            self.assertEqual(s.decode(wire), data)

    def test_stale_and_excess_lines_do_not_invoke_diff(self):
        with patch.object(sp, "Popen", side_effect=AssertionError("unexpected diff")):
            for seen, old in ((OLD, OTHER), (OLD, b""), (b"", OLD)):
                wire = s.reply(digest(seen), old, NEW)
                self.assertEqual(wire, header("STALE", NEW)+NEW)
                self.assertEqual(s.decode(wire), NEW)
            lines = b"\n"*(reader.MAX_LINES//2)
            wire = s.reply(digest(lines), lines, lines+b"\n")
            self.assertEqual(wire, header("FULL", lines+b"\n")+lines+b"\n")
            self.assertEqual(s.decode(wire), lines+b"\n")

    def test_invalid_inputs(self):
        for bad in (b"\xff", b"x"*(reader.MAX_BYTES+1)):
            with self.assertRaises(ValueError):
                s.snapshot(bad)
            for a,b in ((bad,b""), (b"",bad)):
                with self.assertRaises(ValueError):
                    s.reply(digest(OLD), a, b)
        half = b"x"*(reader.MAX_BYTES//2)
        with self.assertRaises(ValueError):
            s.reply(digest(half), half, half+b"!")
        for bad in ("", "0"*63, "0"*65, "X"*64, " " + digest(OLD), digest(OLD)+"\n"):
            with self.assertRaises(ValueError):
                s.reply(bad, OLD, NEW)

    def test_noncanonical_and_corrupt_replies(self):
        data = b"abc"
        h = digest(data).encode()
        for bad in (b"", b"SNAP", b"SNAP 3 "+h, b"SNAP  3 "+h+b"\nabc",
                    b"SNAP 03 "+h+b"\nabc", b"SNAP +3 "+h+b"\nabc",
                    b"FULL -1 "+h+b"\nabc", b"STALE 3 "+h+b"\r\nabc",
                    b"FULL 3 "+h.upper()+b"\nabc", b"FULL 3 "+h[:-1]+b"\nabc",
                    b"OTHER 3 "+h+b"\nabc", header("FULL",b"\xff")+b"\xff",
                    b"SNAP "+b"9"*4096+b" "+h+b"\nabc"):
            with self.assertRaises(ValueError):
                s.decode(bad)
        for tag in ("SNAP", "FULL", "STALE"):
            for bad in (b"", b"ab", b"abcd", b"Abc"):
                with self.assertRaises(ValueError):
                    s.decode(header(tag,data)+bad)

    def test_cli_no_partial_output(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a").write_bytes(OLD)
            Path(d, "bad").write_bytes(b"\xff")
            for args in ([], ["--snapshot", "bad"], ["--snapshot", "a", "a"],
                         ["--seen", "abc", "a", "a"], ["--seen", digest(OLD), "a"],
                         ["--seen", digest(OLD), "a", "missing"],
                         ["--seen", digest(OLD), "a", "bad"]):
                p = invoke(d, *args)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(p.stdout, b"")
                self.assertTrue(p.stderr)


@unittest.skipUnless(shutil.which("diff"), "requires GNU diff")
class Updates(unittest.TestCase):

    def test_round_trip(self):
        edges = [(b"",b""), (b"",OLD), (OLD,NEW), (b"a\r\n", b"a\n"),
                 (COMMON+b"x", COMMON+b"y"), (COMMON, COMMON[:-1]),
                 (b"d1 1\na0 2\n"+COMMON, b"a0 1\n\0\n"+COMMON),
                 (COMMON+b"\0", COMMON+"🙂".encode()),
                 (b"\n"*(reader.MAX_LINES//2),)*2, (b"x"*(reader.MAX_BYTES//2),)*2]
        for a,b in edges:
            for old,new in ((a,b),(b,a)):
                seen = digest(old)
                wire = s.reply(seen, old, new)
                full = header("FULL",new)+new
                self.assertLessEqual(len(wire),len(full))
                if wire.startswith(b"RCS "):
                    self.assertLess(len(wire),len(full))
                    self.assertTrue(wire.startswith(header("RCS",new)+rcs_packet.NOTE))
                    self.assertEqual(s.decode(wire, old, seen),new)
                else:
                    self.assertEqual(wire,full)
                    self.assertEqual(s.decode(wire),new)

    def test_strict_gate_including_headers(self):
        # With no edit the script is empty. The RCS tag saves one byte.
        for n in (len(rcs_packet.NOTE)-1, len(rcs_packet.NOTE)):
            data = b"x"*n
            wire = s.reply(digest(data), data, data)
            full = header("FULL", data)+data
            delta = header("RCS", data)+rcs_packet.NOTE
            self.assertEqual(wire, delta if len(delta)<len(full) else full)

    def test_wrong_base_and_same_size_change(self):
        seen = digest(OLD)
        wire = s.reply(seen, OLD, NEW)
        self.assertEqual(wire, header("RCS",NEW)+rcs_packet.NOTE+b"d1 1\na1 1\nnew\n")
        # Even with OTHER the replacement would reconstruct the exact NEW.
        # The decoder must check the old digest independently of the result.
        for old, token in ((None,None), (OLD,None), (None,seen), (OTHER,seen), (OLD,digest(OTHER))):
            with self.assertRaises(ValueError):
                s.decode(wire, old, token)
        for bad in (wire[:-1], wire+b"!", wire[:-4]+b"New\n",
                    wire.replace(rcs_packet.NOTE,b"",1), wire.replace(b"d1 1\n", b"d0 1\n",1)):
            with self.assertRaises(ValueError):
                s.decode(bad, OLD, seen)

    def test_diff_failure(self):
        with patch.object(sp, "Popen", side_effect=OSError("diff unavailable")):
            with self.assertRaises((ValueError, OSError)):
                s.reply(digest(OLD), OLD, NEW)

    def test_cli_observed_file_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            old, new = "--old", "new имя"
            Path(d,old).write_bytes(OLD)
            Path(d,new).write_bytes(NEW)
            first = invoke(d,"--snapshot","--",old)
            self.assertEqual((first.returncode,first.stdout,first.stderr),(0,s.snapshot(OLD),b""))
            seen = first.stdout.partition(b"\n")[0].split()[-1].decode()
            args = ("--seen",seen,"--",old,new)
            p = invoke(d,*args)
            self.assertEqual((p.returncode,p.stderr),(0,b""))
            self.assertEqual(s.decode(p.stdout,OLD,seen),NEW)
            Path(d,old).write_bytes(OTHER)
            stale = invoke(d,*args)
            self.assertEqual((stale.returncode,stale.stderr),(0,b""))
            self.assertEqual(stale.stdout,header("STALE",NEW)+NEW)


if __name__ == "__main__":
    unittest.main()
