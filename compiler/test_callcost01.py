"""Source and oracle checks, no timing during unittest discovery."""
import unittest

from versus_c.calls.measure import TASKS, expected, nova, MAX, sample


class CallCostTests(unittest.TestCase):
    def test_driver_domain(self):
        self.assertEqual(expected([]), (0, 0))
        self.assertEqual(expected([0, 1, 17]), (58, 26 + 1 + 1 + 2 + 1 + 9))
        # Unbounded Python reference for both numeric extremes.
        for x in (0, 1, 16, 17, 18, 30, 31, 32, 113, 130, MAX-1, MAX):
            def value(t):
                return t % 31 + 1 + 8*(t % 113 == 17)
            self.assertEqual(expected([x]), (2*value(x), value(x)+value(x//2)))

    def test_library_path(self):
        for task in TASKS:
            generated = nova(task)
            body = generated.split("size_t fn_summary(", 2)[-1]
            self.assertEqual(body.count("fn_fee("), 1 if task == "repeat" else 2)
            self.assertIn("overflow", body)

    def test_order_and_extremes(self):
        rows = dict(sample(4096))
        self.assertEqual(rows["random"][:2], [0, MAX])
        self.assertEqual(sorted(rows["random"]), sorted(rows["grouped"]))
        self.assertEqual(expected(rows["random"]), expected(rows["grouped"]))
        self.assertTrue(all(x % 113 == 17 for x in rows["hits"]))
        self.assertTrue(all(0 <= x <= MAX for data in rows.values() for x in data))
