"""Synthetic controls for aligning two revisions. No tokenizer or compiler."""
from itertools import combinations, permutations
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from trials.readpacks import anchors, reader, pack


def files(left, right):
    return [("old/пример", left.encode()), ("new/пример", right.encode())]


def revisions(order):
    left = right = "    // shared header\r\n" * 24
    for i in order:
        line = f"    let value{i} = read_input_word(xs, previous, offset) // общий текст\n"
        left += (f"    removed{i}()\n" if i in (0, 3) else "") + line
        right += (f"    added{i}()\n" if i in (1, 2, 4) else "") + line
    return left+"end_old\n", right+"end_new\n"


class AlignmentTests(unittest.TestCase):
    def check_pair(self, left, right):
        body = anchors.blocks(left, right)
        self.assertEqual(pack.decode("ab", body), {"a": left, "b": right})
        pair = files(left, right)
        standard = reader.encode(pair)
        aligned = reader.encode(pair, align=True)
        self.assertLessEqual(len(aligned), len(standard))
        self.assertEqual(reader.decode(aligned), pair)
        return standard, aligned

    def test_ten_permutations_with_separated_edits(self):
        # All rotations of both orientations, with both orders of the pair.
        for order in ("01234", "43210"):
            for offset in range(5):
                left, right = revisions(map(int, order[offset:]+order[:offset]))
                for a, b in ((left, right), (right, left)):
                    regular, aligned = self.check_pair(a, b)
                    self.assertLess(len(aligned), len(regular))

    def test_ordered_matches(self):
        # Compare with exhaustive subsequences rather than another LIS implementation.
        source = "abcde"
        for target in permutations(source):
            matches = list(anchors._anchors(source, target))
            lengths = (n for n in range(6) for seq in combinations(target, n)
                       if list(seq) == sorted(seq))
            self.assertEqual(len(matches), max(lengths))
            self.assertTrue(all(source[i] == target[j] for i, j in matches))
            self.assertTrue(all(i < x and j < y
                                for (i, j), (x, y) in zip(matches, matches[1:])))
        self.assertEqual(list(anchors._anchors("xxabz", "xaybbz")), [(2, 1), (4, 5)])

    def test_edges(self):
        for a, b in [("\n", "\n"), ("x\n", "x\nx\n"), ("x\nx\n", "x\n"),
                     ("a\nb\nc\n", "c\nb\na\n"), ("\tа\r\n\n", " а\n\r\n"),
                     ("x\ny\nx\nz\nx\n", "p\nx\ny\nx\nq\nz\nx\n")]:
            self.check_pair(a, b)
        same = "a\n\nb\r\n" * 30
        self.assertEqual(anchors.blocks(same, same), "@*\n"+same)
        self.check_pair(same, same)

    def test_refusals(self):
        text = "word\n" * 64
        for bad in ("", "word", "@*\n", "start\n@b\n"):
            for a, b in ((text, bad), (bad, text)):
                self.assertIsNone(anchors.blocks(a, b))
                pair = files(a, b)
                self.assertEqual(reader.encode(pair, align=True), reader.plain(pair))
        pair = files("x\n", "x\n")
        self.assertEqual(reader.encode(pair, align=True), reader.plain(pair))
        for invalid in ([], pair[:1], pair+pair[:1]):
            with self.assertRaises(ValueError):
                reader.encode(invalid, align=True)

    def test_existing_grouping_wins_on_repeated_middle(self):
        middle = "    repeated()\n" * 50
        left, right = "a\n"+middle+"x\n", "b\n"+middle+"y\n"
        regular, aligned = self.check_pair(left, right)
        self.assertLess(len(regular), len(reader.plain(files(left, right))))
        self.assertEqual(aligned, regular)

    def test_caps(self):
        row = "x" * (reader.MAX_BYTES//2 - 1) + "\n"
        self.check_pair(row, row)
        with self.assertRaises(ValueError):
            reader.encode(files(row, "x"+row), align=True)
        rows = "\n" * (reader.MAX_LINES//2)
        pair = files(rows, rows)
        self.assertLess(len(reader.encode(pair, align=True)), len(reader.plain(pair)))
        pair = files(rows, rows+"\n")
        self.assertEqual(reader.encode(pair, align=True), reader.plain(pair))

    def test_token_guard(self):
        pair = files(*revisions(range(5)))
        full = reader.plain(pair)
        grouped = reader.encode(pair)
        aligned = reader.encode(pair, align=True)
        self.assertLess(len(aligned), len(grouped))
        self.assertLess(len(grouped), len(full))
        for cost, wanted in ((19, aligned), (20, grouped), (21, grouped)):
            scores = {full.decode(): 30, grouped.decode(): 20, aligned.decode(): cost}
            self.assertEqual(reader.encode(pair, scores.__getitem__, align=True), wanted)

    def test_cli(self):
        script = Path(reader.__file__).resolve()
        with tempfile.TemporaryDirectory() as root:
            pair = list(zip(("old", "new"), map(str.encode, revisions(range(5)))))
            for name, data in pair:
                Path(root, name).write_bytes(data)
            result = subprocess.run([sys.executable, "-BS", script, "--align", "--", "old", "new"],
                                    cwd=root, capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            self.assertEqual(result.stdout, reader.encode(pair, align=True))
            self.assertEqual(reader.decode(result.stdout), pair)


if __name__ == "__main__":
    unittest.main()
