"""Check the isolated stack bound and single reservation against checked Nova."""

import unittest

from ir01 import optimize
from test_count01 import SIMPLE, PROBE
from test_effects01 import trapped
from test_native01 import execute
from versus_c.integration.reduction import lower

STEP = "hash = hash + keys[j]"


class Reductions(unittest.TestCase):
    def test_snapshot(self):
        for pack in (True, False):
            code, _, pre = lower(SIMPLE, pack=pack, reserve=True, snapshot=True)
            self.assertIn("Array_0_usize nova_input=", code)
            self.assertEqual(pre, ["summary"])
            probe = PROBE.replace(
                "size_t input[]",
                """
    Array_0_usize empty={.len=0,.data=NULL};
    if(fn_summary(&empty))abort();
    size_t input[]""",
            )
            execute("#define NOVA_CAP 6\n" + code, probe)
            self.assertEqual(
                trapped(
                    "#define NOVA_CAP 1\n" + code,
                    "size_t a[]={1,2}; Array_0_usize v={.len=2,.data=a}; fn_summary(&v)",
                ),
                (-6, b"6:9: Nova trap: stack capacity\n"),
            )
        with self.assertRaises(ValueError):
            lower(SIMPLE, snapshot=True)
        other = (
            SIMPLE.replace("events: &Array<usize>", "events: usize")
            .replace("events.len", "events")
            .replace("events[i]", "i")
        )
        plain = lower(other, reserve=True)
        self.assertEqual(plain[2], ["summary"])
        self.assertEqual(plain, lower(other, reserve=True, snapshot=True))

    def test_combinations(self):
        for pack in (True, False):
            for stream, reserve in ((False, False), (False, True), (True, False)):
                for bounded in (True, False):
                    code, sites, pre = lower(
                        SIMPLE,
                        pack=pack,
                        stream=stream,
                        reserve=reserve,
                        bounded=bounded,
                    )
                    self.assertEqual(
                        sites, [("summary", "16:16", 250)] if bounded else []
                    )
                    self.assertEqual(pre, ["summary"] if reserve else [])
                    self.assertEqual(
                        code.count("NOVA_LIMIT(size_t) > SIZE_MAX / UINT64_C(250)"),
                        (1 + stream) * bounded,
                    )
                    execute("#define NOVA_CAP 6\n" + code, PROBE)

    def test_bounds_and_names(self):
        other = SIMPLE.replace("hash", "amount").replace("keys", "data")
        other = other.replace("% 251", "% 65537").replace(
            "amount + data[j]", "data[j] + amount"
        )
        for stream in (True, False):
            _, sites, _ = lower(other, stream=stream)
            self.assertEqual([(n, u) for n, pos, u in sites], [("summary", 65536)])

    def test_reject(self):
        for text in (
            SIMPLE.replace(STEP, STEP + "\n        hash = hash + 1"),
            SIMPLE.replace(STEP, STEP + "\n        if count > 0 { hash = 0 }"),
            SIMPLE.replace(STEP, "hash = hash + count"),
            SIMPLE.replace(STEP, "hash = hash + keys[j] * 2"),
            SIMPLE.replace("hash: usize = 0", "hash: usize = 1"),
            SIMPLE.replace(" % 251", ""),
            SIMPLE.replace(
                "keys.push(events[i] % 251)", "if i > 0 { keys.push(events[i] % 251) }"
            ),
            SIMPLE.replace("j = j + 1", "j = j + 2"),
            SIMPLE.replace("j < keys.len", "j < events.len"),
            SIMPLE.replace(STEP, "if j > 0 { " + STEP + " }"),
        ):
            for stream in (False, True):
                old, _ = optimize(text, compact=True, prove_count=True, stream=stream)
                code, sites, _ = lower(text, stream=stream)
                self.assertEqual(sites, [], text)
                self.assertEqual(code, old.build(True))

    def test_reservation_reject(self):
        for push in (
            "if i > 0 { keys.push(events[i] % 251) }",
            "keys.push(10 / events[i])",
            "keys.push(events[i] + 1)",
        ):
            text = SIMPLE.replace("keys.push(events[i] % 251)", push)
            code, _, reserved = lower(text, reserve=True, bounded=False)
            self.assertEqual(reserved, [])
            self.assertEqual(
                code, optimize(text, compact=True, prove_count=True)[0].build(True)
            )
        with self.assertRaises(ValueError):
            lower(SIMPLE, reserve=True, stream=True)

    def test_failure_order(self):
        # The target limit cannot guarantee that even two values fit.
        wide = SIMPLE.replace("% 251", "% 9223372036854775809")
        call = (
            "size_t a[]={1ULL<<63,1ULL<<63};"
            "Array_0_usize xs={.data=a,.len=2}; fn_summary(&xs)"
        )
        for stream, reserve in ((False, False), (True, False), (False, True)):
            code, sites, _ = lower(wide, stream=stream, reserve=reserve)
            self.assertEqual(sites, [("summary", "16:16", 1 << 63)])
            for cap, reason in (
                (1, "6:9: Nova trap: stack capacity"),
                (2, "16:16: Nova trap: overflow"),
            ):
                self.assertEqual(
                    trapped(f"#define NOVA_CAP {cap}\n" + code, call),
                    (-6, (reason + "\n").encode()),
                )
