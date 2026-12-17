"""Semantic and native checks for single-consumer chains of varying lengths."""

import operator
import os
import random
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from fusion01 import MAX, MIN, compose
from loopir01 import Loop
from nova01 import Compiler

WORK = (Path(__file__).parent / "versus_c/chains/work.nova").read_text()
OPS = [
    "short",
    "classic",
    "compact",
    "split",
    "window",
    "tally",
    "highest",
    "lowest",
    "search",
    "signed_sum",
    "holes",
    "huge",
    "early",
    "deep",
]
EXTRA = """
fn holes(xs: &Array<i32>) -> usize {
    let a = skip(&xs)
    let b = shift(&a)
    let c = skip(&b)
    return count(&c)
}
fn huge(xs: &Array<i32>) -> i32 {
    let a = big(&xs)
    let b = big(&a)
    let c = keep(&b)
    return sum(&c)
}
fn early(xs: &Array<i32>) -> usize {
    let a = keep(&xs)
    return first(&a)
}
"""
PREFIX = (
    WORK[: WORK.index("fn shift")].replace("keep", "skip").replace("v >= 0", "v != 17")
)
BIG = (
    WORK[WORK.index("fn shift") : WORK.index("fn sum")]
    .replace("shift", "big")
    .replace("+ 7", "+ 2147483647")
)
DEEP = (
    "fn deep(xs: &Array<i32>) -> i32 {\n    let t0 = keep(&xs)\n"
    + "".join(f"    let t{i} = shift(&t{i - 1})\n" for i in range(1, 18))
    + "    return sum(&t17)\n}\n"
)
SOURCE = WORK + PREFIX + BIG + EXTRA + DEEP
COMPARE = {
    "<": operator.lt,
    ">": operator.gt,
    "==": operator.eq,
    "!=": operator.ne,
    ">=": operator.ge,
    "<=": operator.le,
}
PROBE = r"""
#include <assert.h>
int main(int argc, char **argv){
    size_t slots=sizeof(lanes_Array_0_i32)/sizeof(NStack);
    size_t busy=argc==2 ? slots-strtoul(argv[1],NULL,10):0;
    for(size_t j=0;j<busy;++j) (void)open_Array_0_i32(NULL,"probe");
    int op, n;
    while(scanf("%d%d",&op,&n)==2){
        assert(n>=0 && n<=70);
        int32_t *p=malloc((n+1)*sizeof(int32_t));
        for(int i=0;i<n;++i)assert(scanf("%d",&p[i+1])==1);
        Array_0_i32 a={.data=p+1,.len=(size_t)n};
        long long result=0;
        switch(op){
        CASES
        default:abort();
        }
        printf("%lld\n",result);
        for(size_t j=0;j<slots;++j){
            assert(lanes_Array_0_i32[j].depth==(j<busy));
            assert(!lanes_Array_0_i32[j].top);
        }
        free(p);
    }
}
""".replace(
    "CASES",
    "\n".join(f"case {i}:result=fn_{name}(&a);break;" for i, name in enumerate(OPS)),
)


def build(root, mode):
    c = Compiler(
        SOURCE,
        opt_ranges=True,
        loop_ir=None
        if mode == "staged"
        else "portable"
        if mode == "portable"
        else "auto",
        fuse_loops=mode != "staged",
        elide_frames=mode == "cached",
    )
    code = c.build(True)
    if mode != "staged":
        assert {k for k, v in c.info.items() if "fusion" in v} == set(OPS)
        # Reject spurious arithmetic replay on successful in-capacity calls.
        # Error tests below still exercise the actual replay path.
        assert code.count("if (bad) return staged_") == len(OPS)
        code = code.replace(
            "if (bad) return staged_",
            'if (bad && getenv("NO_REPLAY")) abort();\nif (bad) return staged_',
        )
    flags = ["-O3", "-std=c11", "-pedantic-errors", "-march=native", "-DNOVA_CAP=64"]
    if mode == "static":
        flags += ["-U__AVX2__", "-DNOVA_STATIC_STACKS"]
    if os.getenv("FUSION_SANITIZE"):
        flags += [
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    app = root / mode
    sp.run(
        ["cc", *flags, "-x", "c", "-", "-o", app],
        text=True,
        input=code + PROBE,
        check=True,
    )
    return app


def case(name, xs):
    return f"{OPS.index(name)} {len(xs)} " + " ".join(map(str, xs)) + "\n"


class Chains(unittest.TestCase):
    def test_composition(self):
        rng = random.Random(4792)
        edges = [MIN, MIN + 1, -23, -1, 0, 1, 7, 17, MAX - 7, MAX - 1, MAX]
        for _ in range(1500):
            stages = []
            for _ in range(rng.randrange(1, 18)):
                k = rng.choice([0, 1, 7, 17, MAX, MAX - 3, rng.randrange(MAX)])
                if rng.randrange(2):
                    stages.append(Loop("filter", "i32", rng.choice(list(COMPARE)), k))
                else:
                    stages.append(Loop("map", "i32", "add", k))
            plan = compose([*stages, Loop("reduce", "i32", "checked_sum")], [])
            for x in [*edges, rng.randint(MIN, MAX)]:
                y = x
                accepted = True
                failed = False
                for s in stages:
                    if s.op == "map":
                        y += s.constant
                        if y > MAX:
                            failed = True
                            accepted = False
                            break
                    elif not COMPARE[s.test](y, s.constant):
                        accepted = False
                        break
                self.assertEqual(any(a <= x <= b for a, b in plan.live), accepted)
                self.assertEqual(any(a <= x <= b for a, b in plan.traps), failed)
                if accepted:
                    self.assertEqual(x + plan.delta, y)

    def test_shared_results_declined(self):
        text = WORK.replace("let f = keep(&e)", "let f = keep(&d)")
        c = Compiler(text, loop_ir="auto", fuse_loops=True)
        c.build(True)
        self.assertNotIn("fusion", c.info["split"])
        self.assertIn("fusion", c.info["window"])

    def test_native(self):
        rng = random.Random(1741)
        data = []
        for n in range(65):
            for _ in range(4):
                xs = [
                    rng.choice(
                        [
                            -512,
                            -8,
                            -7,
                            0,
                            1,
                            10,
                            17,
                            192,
                            193,
                            199,
                            200,
                            511,
                            rng.randrange(-512, 512),
                        ]
                    )
                    for _ in range(n)
                ]
                data.extend(case(k, xs) for k in OPS if k != "huge")
        data.extend(
            [
                case("huge", [MIN]),
                case("huge", [MIN + 1]),
                case("short", [MAX]),
                case("lowest", [MIN]),
                case("search", [10, -20, 10]),
                case("signed_sum", [MIN, -14]),
            ]
        )
        traps = [
            ("window", [MAX], None, "16:21: Nova trap: overflow"),
            ("window", [MAX], 1, "16:21: Nova trap: overflow"),
            ("window", [MAX], 0, "13:5: Nova trap: no free data stack"),
            ("window", [0], 1, "2:5: Nova trap: no free data stack"),
            ("search", [10, MAX], None, "16:21: Nova trap: overflow"),
            ("tally", [MAX], None, "16:21: Nova trap: overflow"),
            ("split", [MAX - 20, MAX], None, "16:21: Nova trap: overflow"),
            ("highest", [MAX], None, "16:21: Nova trap: overflow"),
            ("signed_sum", [MIN, -15, 100], None, "26:17: Nova trap: overflow"),
            ("short", [0] * 65, None, "6:21: Nova trap: stack capacity"),
        ]
        with tempfile.TemporaryDirectory() as d:
            for mode in ("staged", "auto", "portable", "static", "cached"):
                app = build(Path(d), mode)
                actual = sp.check_output(
                    [app],
                    text=True,
                    input="".join(data),
                    env={**os.environ, "NO_REPLAY": "1"},
                )
                if mode == "staged":
                    expected = actual
                self.assertEqual(actual, expected)
                self.assertEqual(
                    sp.check_output([app], text=True, input=case("short", [-1] * 65)),
                    "0\n",
                )
                for name, xs, slots, why in traps:
                    with self.subTest(mode=mode, name=name, slots=slots):
                        args = [app] if slots is None else [app, str(slots)]
                        r = sp.run(
                            args,
                            text=True,
                            input=case(name, xs),
                            capture_output=True,
                            check=False,
                        )
                        self.assertLess(r.returncode, 0)
                        self.assertEqual(r.stderr, why + "\n")
