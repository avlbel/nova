"""An integrated proof must be independent of the forwarding decision."""

import json
from pathlib import Path
import tempfile
import unittest

from ir01 import optimize
from test_count01 import SIMPLE, STEP, PROBE
from test_integration01 import BIND, command
from test_native01 import execute
from test_effects01 import trapped
from versus_c.count.proof import generate
from versus_c.stream.measure import MULTI

TALLY = (Path(__file__).parent / "versus_c/integration/tally.nova").read_text()
FILTER = TALLY.replace(
    "flags.push(xs[i] < floor)", "if i > 0 { flags.push(xs[i] < floor) }"
)
DRIVER = """
int main(void){
    int32_t data[]={INT32_MIN,-1,0,1,INT32_MAX,3,-4,-1};
    Array_0_i32 xs={.data=data};
    for(xs.len=0;xs.len<=8;xs.len++){
        for(int32_t threshold=-5;threshold<=5;threshold++){
            size_t expected=0;
            for(size_t j=0;j<xs.len;j++)if(data[j]<threshold)expected+=1+(j>1);
            if(fn_tally(&xs,threshold)!=expected)abort();
        }
    }
    return 0;
}
"""


class Counts(unittest.TestCase):
    def test_equal_to_experiment(self):
        for text, fn in [(SIMPLE, "summary"), (MULTI, "summary"), (TALLY, "tally")]:
            for stream in (False, True):
                old, sites = generate(text, stream=stream)
                new, g = optimize(text, prove_count=True, stream=stream, compact=True)
                self.assertEqual(new.build(True), old)
                self.assertEqual(sites, [(fn, p) for p in new.trace[fn]["count_sites"]])
                self.assertEqual(new.trace[fn]["fused"], stream)
                marked = [
                    (fn, v.site)
                    for v in g[fn].ops
                    if v.proof == "conditional count" and not v.risks
                ]
                self.assertEqual(marked, sites)
                self.assertEqual(len(marked), 2 if fn == "tally" else 1)

    def test_transfer(self):
        for stream in (False, True):
            for pack in (False, True):
                for text, probe in [(TALLY, DRIVER), (SIMPLE, PROBE)]:
                    c, _ = optimize(text, prove_count=True, stream=stream, pack=pack)
                    execute("#define NOVA_CAP 8\n" + c.build(True), probe)

    def test_every_short_pattern(self):
        # The second condition may observe the first increment in this iteration.
        # It then counts the odd-numbered hits, including the first one.
        dependent = TALLY.replace("fn tally(", "fn dependent(").replace(
            "j > 1 && flags[j]", "low % 2 == 1 && flags[j]"
        )
        source = TALLY + "\n" + dependent
        driver = """
static size_t ones(size_t bits) {
    size_t n = 0;
    for (; bits; bits &= bits - 1) ++n;
    return n;
}
int main(void) {
    int32_t data[16];
    Array_0_i32 xs = {.data=data};
    for (xs.len=0; xs.len<=16; ++xs.len) {
        for (size_t mask=0; mask<((size_t)1 << xs.len); ++mask) {
            for (size_t i=0; i<xs.len; ++i)
                data[i] = ((mask >> i) & 1) ? INT32_MIN : INT32_MAX;
            size_t hits = ones(mask);
            if (fn_tally(&xs, 0) != hits + ones(mask >> 2)) abort();
            if (fn_dependent(&xs, 0) != hits + (hits+1)/2) abort();
        }
    }
    return 0;
}
"""
        for stream in (False, True):
            for proof in (False, True):
                with self.subTest(stream=stream, proof=proof):
                    c, _ = optimize(source, stream=stream, prove_count=proof)
                    for fn in ("tally", "dependent"):
                        self.assertEqual(c.trace[fn]["fused"], stream)
                        if proof:
                            self.assertEqual(len(c.trace[fn]["count_sites"]), 2)
                    execute("#define NOVA_CAP 16\n" + c.build(True), driver)

    def test_keep(self):
        for src in (
            SIMPLE.replace(STEP, STEP + "\n count = count + 1"),
            SIMPLE.replace(STEP, "count = count + 2"),
            SIMPLE.replace("count: usize = 0", "count: usize = 1"),
            SIMPLE.replace(STEP, "if j > 0 { " + STEP + " }"),
            SIMPLE.replace("j < keys.len", "j <= keys.len"),
            SIMPLE.replace("var j:", "count = 1\n var j:"),
            "fn touch(x: &mut usize) {}\n"
            + SIMPLE.replace(STEP, STEP + "\n touch(&mut count)"),
            FILTER,
        ):
            for stream in (False, True):
                old, _ = optimize(src, stream=stream)
                c, _ = optimize(src, stream=stream, prove_count=True)
                self.assertEqual(old.build(True), c.build(True))
                self.assertFalse(any(t["count_sites"] for t in c.trace.values()))
        with self.assertRaises(ValueError):
            optimize(SIMPLE, prove_count=True, eliminate=False)
        with self.assertRaises(ValueError):
            optimize(SIMPLE, prove_count=True, fuse_lookup=True)

    def test_priority(self):
        start = SIMPLE.replace(
            "count: usize = 0", "count: usize = 18446744073709551614"
        )
        conflict = SIMPLE.replace("hash + keys[j]", "hash / (keys[j] - 100)")
        call = (
            "size_t a[]={100,100}; Array_0_usize xs={.data=a,.len=2}; fn_summary(&xs)"
        )
        for src, cap, msg in [
            (start, 2, "15:37: Nova trap: overflow"),
            (conflict, 1, "6:9: Nova trap: stack capacity"),
            (conflict, 2, "16:16: Nova trap: zero divisor"),
        ]:
            for stream in (False, True):
                c, _ = optimize(src, stream=stream, prove_count=True)
                self.assertEqual(
                    bool(c.trace["summary"]["count_sites"]), src == conflict
                )
                self.assertEqual(
                    trapped(f"#define NOVA_CAP {cap}\n" + c.build(True), call),
                    (-6, (msg + "\n").encode()),
                )

    def test_cli(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "probe.nova"
            src = TALLY + "\n" + BIND
            path.write_text(src)
            for stream in (False, True):
                flags = ["--library", "--opt-ir", "--ir-count"]
                if stream:
                    flags += ["--ir-fusion", "stream"]
                c, _ = optimize(src, stream=stream, prove_count=True, compact=True)
                p = command(path, *flags, "--emit-c")
                self.assertEqual(p.stdout, c.build(True), p.stderr)
                data = json.loads(command(path, *flags, "--inspect").stdout)
                self.assertEqual(data["tally"]["ir"]["count_sites"], ["12:29", "13:40"])
                self.assertEqual(data["run"]["ir"]["count_sites"], [])
                self.assertEqual(data["run"]["ir"]["deferred"], "compact_store")
            for flags in (
                [],
                ["--opt-ir", "--no-ir-eliminate"],
                ["--opt-ir", "--ir-fusion", "lookup"],
            ):
                self.assertEqual(
                    command(
                        path, "--library", "--check", "--ir-count", *flags
                    ).returncode,
                    2,
                )
