"""Lossless two-file replies with a GNU RCS script and a strict byte gate."""
from random import Random
import shutil
import unittest

from trials.readpacks import rcs_packet as codec, reader


def pair(old, new):
    return [('старая\n"a".nova', old), ("--new\t🙂.nova", new)]


class LegacyPackets(unittest.TestCase):
    def test_existing_formats(self):
        same = "    let поле = vector[i]\r\n".encode() * 48
        for n in (1, 2, 3, 8):
            files = [("один путь", same + f"{i}\n".encode()) for i in range(n)]
            plain, grouped = reader.plain(files), reader.encode(files)
            if n > 1:
                self.assertLess(len(grouped), len(plain))
            for wire in (plain, grouped):
                self.assertEqual(codec.decode(wire), files)
        files = pair(same + b"x\ny\n" + same, same + b"a\nx\n" + same)
        self.assertEqual(codec.decode(reader.encode(files, align=True)), files)

    def test_invalid_wire(self):
        for wire in (None, "text", b"", b"[", b"[]\n", b'[[\"x\",true]]\na\nx',
                     b'[["x",1]]\na\n\xff', b'[["x",0]]\nb\n', b"["*2000+b"\n"):
            with self.assertRaises(ValueError):
                codec.decode(wire)


@unittest.skipUnless(shutil.which("diff"), "requires GNU diff")
class RcsTests(unittest.TestCase):
    def check_pair(self, old, new):
        files = pair(old, new)
        previous = reader.encode(files, align=True)
        forced = codec.encode(files)
        self.assertIsInstance(forced, bytes)
        forced.decode("utf-8")
        self.assertEqual(codec.decode(forced), files)
        chosen = codec.choose(files)
        self.assertEqual(chosen, forced if len(forced) < len(previous) else previous)
        self.assertEqual(codec.decode(chosen), files)
        self.assertEqual(files, pair(old, new))
        return forced, chosen

    def test_round_trip_both_directions(self):
        for old, new in (
            (b"", b""), (b"", b"\n"), (b"", b"\0\n\0"),
            (b"a\r", b"a\r\n"), (b"x\ny", b"x\ny\n"),
            (b"d1 1\na0 2\n", b"a12 1\na0 1\nd1 1\n"),
            (b"\t@*\n@ab\n", b"\r\t@a\n\n@*"),
            (b"same\nsame\nx\nsame\n", b"same\nx\nsame\nx\n"),
            ("\ufeffодин\u2028два\0\r\n🙂".encode(), "e\u0301\r\n三\n".encode()),
        ):
            for a, b in ((old, new), (new, old)):
                with self.subTest(a=a, b=b):
                    self.check_pair(a, b)

    def test_gnu_script_old_line_numbers_and_inserted_commands(self):
        old = b"one\ntwo\nthree\nfour\n"
        new = b"begin\none\nd1 2\na1 1\nthree\nfour\n"
        script = b"a0 1\nbegin\nd2 1\na2 2\nd1 2\na1 1\n"
        self.assertTrue(self.check_pair(old, new)[0].endswith(script))
        self.assertTrue(self.check_pair(old, b"")[0].endswith(b"d1 4\n"))
        self.assertTrue(self.check_pair(b"", b"\0tail")[0].endswith(b"a0 1\n\0tail"))

    def test_shuffled_lines(self):
        rng = Random(281226)
        lines = [b"", b"dup", b"dup", b"\0", b"a0 2", b"d9 1",
                 b"@*", b"\r", "Я\u0085\u2029".encode(), "🙂".encode()]
        for i in range(72):
            left = rng.sample(lines, len(lines))
            right = left.copy()
            rng.shuffle(right)
            if i % 3:
                del right[rng.randrange(len(right))]
            if i % 5:
                right.insert(rng.randrange(len(right)+1), b"\taddition\r")
            with self.subTest(i=i):
                self.check_pair(b"\n".join(left) + b"\n"*(i%2),
                                b"\n".join(right) + b"\n"*((i//2)%2))

    def test_strict_byte_choice(self):
        # No final LF: align uses plain. For identical files RCS omits
        # exactly one copy. Both formats carry the same metadata.
        empty = pair(b"", b"")
        gap = len(codec.encode(empty)) - len(reader.encode(empty, align=True))
        self.assertGreater(gap, 4)
        for size in (gap-1, gap, gap+1):
            data = b"x"*size
            forced, chosen = self.check_pair(data, data)
            previous = reader.encode(pair(data, data), align=True)
            self.assertEqual(len(forced)-len(previous), gap-size)
            self.assertNotEqual(forced, previous)
            self.assertEqual(chosen, forced if size > gap else previous)
        # More bytes but fewer Unicode code points than the crossover.
        data = "🙂".encode() * (gap//4+1)
        forced, chosen = self.check_pair(data, data)
        self.assertEqual(chosen, forced)

    def test_limits(self):
        data = b"x"*(reader.MAX_BYTES//2)
        self.check_pair(data, data)
        for encode in (codec.encode, codec.choose):
            with self.assertRaises(ValueError):
                encode(pair(data, data+b"x"))
        rows = b"\n"*(reader.MAX_LINES//2)
        self.check_pair(rows, rows)
        excess = pair(rows, rows+b"\n")
        with self.assertRaises(ValueError):
            codec.encode(excess)
        self.assertEqual(codec.choose(excess), reader.encode(excess, align=True))

    def test_invalid_files(self):
        ok = pair(b"left", b"right")
        for files in ([], ok[:1], ok+ok[:1], tuple(ok), [("a", "x"), ok[1]],
                      [("", b""), ok[1]], [ok[0], ("x\0y", b"")],
                      [ok[0], ("x"*(reader.MAX_PATH+1), b"")],
                      pair(b"\xff", b""), pair(b"", b"\xf0\x80")):
            for encode in (codec.encode, codec.choose):
                with self.assertRaises(ValueError):
                    encode(files)

    def test_corruption(self):
        files = pair(b"\0first\nsecond", b"first\nthird")
        wire = codec.encode(files)
        header = reader.header([[name, len(data)] for name, data in files])
        prefix = header + codec.NOTE
        self.assertTrue(wire.startswith(prefix + files[0][1] + b"\n"))
        separator = len(prefix)+len(files[0][1])
        lengths = reader.header([[files[0][0], len(files[0][1])], [files[1][0], 0]])
        for bad in (b" " + wire, wire[:1], wire[:len(prefix)], wire[:-1], wire+b"!",
                    wire[:separator]+b"?"+wire[separator+1:],
                    prefix+b"\xff"+wire[len(prefix)+1:], wire[:-1]+b"\xff",
                    lengths+wire[len(header):]):
            with self.assertRaises(ValueError):
                codec.decode(bad)


class DeltaChecks(unittest.TestCase):
    def make(self, before, size, delta):
        return reader.header([["a",len(before)],["b",size]])+codec.NOTE+before+b"\n"+delta

    def test_bad_commands(self):
        for command in (b"d0 1\n",b"d1 0\n",b"d01 1\n",b"d1 01\n",b"d1 1",
                        b"d1 1\r\n",b"d3 1\n",b"d1 3\n",b"d1 1\nd1 1\n",
                        b"d1 1\nd2 1\n",b"d2 1\na0 1\nz\n",b"a0 1\n",
                        b"a0 2\nx\n",b"a0 1\nx",b"a0 0\n",b"a3 1\nx\n",
                        b"a0 1\nx\na0 1\ny\n",b"a0 16386\n",b"a1 99999999\n",
                        b"d1 1\na1 1\nx\n?\n",b"a-1 1\nx\n",b"d1 1\n\x00"):
            for size in (0,2,4,6,8):
                with self.subTest(command=command,size=size), self.assertRaises(ValueError):
                    codec.decode(self.make(b"a\nb\n",size,command))

    def test_original_coordinates(self):
        wire = self.make(b"a\nb\nc\nd",8,b"a0 1\nq\nd2 2\na3 1\nok\n")
        self.assertEqual(codec.decode(wire),[("a",b"a\nb\nc\nd"),("b",b"q\na\nok\nd")])

if __name__ == "__main__":
    unittest.main()
