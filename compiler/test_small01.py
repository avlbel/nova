"""Preserve old dynamic inputs and check the encoded boundary independently."""

import unittest
from versus_c.records.domain import TOP
from versus_c.records.extent import batch, samples
from versus_c.records.small import SIZES, SEED, DRIVER_BYTES, foreign


class SmallTests(unittest.TestCase):
    def test_extent(self):
        for changed in (False, True):
            rows = [(TOP, TOP, TOP - i) for i in range(7)]
            d = 192 if changed else 128
            for count in range(8):
                xs, ys = batch(rows, count, changed)
                self.assertEqual(xs[0] >> 16, count)
                self.assertEqual(xs[0] & 65535, 65535)
                prefix = [65535 * 256 + 255 + ((TOP - i) % 16) for i in range(count)]
                values = prefix + [TOP - i for i in range(count, 7)]
                self.assertEqual(
                    ys, values + [v // d for v in values] + [v % d for v in values]
                )

    def test_legacy_and_sizes(self):
        self.assertEqual(samples(False, [1024]), samples(False, [1024], sizes=SIZES))
        data = samples(True, [257], SEED, sizes=SIZES)
        self.assertEqual(len(data), 12)
        for key, (xs, ys, reps) in data.items():
            n, tag, _ = key.split("-")
            self.assertEqual(reps, SIZES[int(n)])
            self.assertEqual(
                xs[0] >> 16, dict(zero=0, half=128, last=256, full=257)[tag]
            )
            self.assertEqual(len(xs), len(ys))

    def test_driver_prepares_once(self):
        before, loop = DRIVER_BYTES.split(b"uint64_t begin =")
        self.assertEqual(before.count(b"prepare(n,a,out)"), 1)
        self.assertIn(b"if (prepare)", before)
        self.assertIn(b"out[i]=a[2*rows+i]", before)
        self.assertNotIn(b"prepare(", loop)
        for lang in ("cpp", "rust", "go", "goose"):
            self.assertNotEqual(foreign(False, lang), foreign(True, lang))
