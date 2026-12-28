"""Small independent controls for D130 packet predictions. No native tools."""
from struct import pack
import unittest

import open_inputs as data
from open_inputs import forecast, native, positions

MISS = (0, 2**31-1, -2**31)


def packet(task, transitions):
    rows = native.records(task, [*transitions, MISS])
    return native.packet(task, list(rows))


class Inputs(unittest.TestCase):
    def test_existing_lengths(self):
        for task in ("S", "T"):
            for n in data.SMALL:
                events = data.grid.sample(str(n), data.SEEDS[0])
                raw = native.packet(task, list(native.records(task, events)))
                want = (n-2, "closed", 0) if n >= 2 else (0, "open", 0)
                self.assertEqual(forecast(task, raw), want)

    def test_window_limit(self):
        for steps in (1023, 1024, 1025):
            for x in (-1, 1):
                p = packet("S", [(1, x, 0)] + [MISS]*(steps-1))
                stop = max(0, steps-1024)
                self.assertEqual(positions("S", p), (0,))
                self.assertEqual(forecast("S", p), (stop, "open", stop))

    def test_different_signs_and_skips(self):
        for sign in (-1, 1):
            # Two groups resolve at different boundaries. All missed pairs count too.
            events = [MISS]*1035
            events[1] = (1, -2*sign, 0)
            events[7] = (1, 0, 2*sign)
            events[-1] = (1, -sign, sign)
            for swapped in (False, True):
                values = [(hit, b, a) for hit, a, b in events] if swapped else events
                p = packet("T", values)
                self.assertEqual(positions("T", p), (7, 1) if swapped else (1, 7))
                self.assertEqual(forecast("T", p), (11, "open", 10))

    def test_no_extra_read_needed(self):
        r = 524288
        for sign in (-1, 1):
            # An open interval does not imply an unresolved actual residue.
            events = [(1, sign*r, 0)] + [MISS]*1024
            zero = packet("S", events)
            self.assertEqual(positions("S", zero), (1025,))
            self.assertEqual(forecast("S", zero), (1, "open", 0))
            events[-1] = (1, sign, 0)
            last = packet("S", events)
            self.assertEqual(positions("S", last), (1024,))
            self.assertEqual(forecast("S", last), (1, "open", 0))

    def test_dense_and_split(self):
        for task in ("S", "T"):
            for seed in data.SEEDS:
                for n in (1030, 1031):
                    prefix = n-1-1024
                    for label in data.EXTRA:
                        events = data.stress(task, label, seed, n)
                        p = native.packet(task, list(native.records(task, events)))
                        at = (0,) if task == "S" else (0, 0)
                        if label == "split":
                            at = (prefix//2,) if task == "S" else (n-2, 0)
                        self.assertEqual(positions(task, p), at)
                        self.assertEqual(forecast(task, p), (prefix, "open", prefix-min(at)))

    def test_bad_packet(self):
        p = packet("S", [(1, 1, 0)])
        # The second decomposition has the correct wide total, but the wrong sign.
        for bad in (p[:55], p[:-1], p+b"x", p[:16]+pack("<Q", 2)+p[24:],
                    p[:24]+pack("<qq", 1, 1-524288)+p[40:]):
            with self.assertRaises(AssertionError):
                forecast("S", bad)
        with self.assertRaises(AssertionError):
            forecast("T", p)


if __name__ == "__main__":
    unittest.main()
