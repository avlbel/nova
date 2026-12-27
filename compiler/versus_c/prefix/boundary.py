"""Factor the timed caller into descriptor initialization and descriptor validation."""
import argparse
import json
from dataclasses import dataclass
from random import Random
import sys

from avx import FORMULAS, New, answer, problem
from loops import OPTIONS, ROOT, build, cli, ratios
from batch import HOST, Scalar

CLIENT = HOST.replace(b"    batch(n,a,out);", b"""    batch(n,a,out);
#ifdef NOVA
    Array_0_usize src = {{0}, n, a}, dst = {{0}, n, out};
#endif""").replace(b"j++) batch(n,a,out);", b"""j++) {
#ifdef NOVA
#ifndef REUSE
        src = (Array_0_usize){{0}, n, a};
        dst = (Array_0_usize){{0}, n, out};
#endif
        if (fn_work(&src, &dst) != n) abort();
#ifndef COUNT_ONLY
        if (src.len != n || dst.len != n || src.data != a || dst.data != out) abort();
#endif
#else
        batch(n,a,out);
#endif
    }""").replace(b"    if (memcmp", b"""#ifdef NOVA
    if (src.len != n || dst.len != n || src.data != a || dst.data != out) abort();
#endif
    if (memcmp""")
assert CLIENT.count(b"fn_work(&src") == 1
SHAPES = {"small": "small", "abi": "abi", "full": "prefix32",
          "count": "prefix32", "reuse": "prefix32", "minimal": "prefix32"}
PAIRS = (("small", "small"), ("small", "full"), ("small", "minimal"), ("small", "abi"),
         ("abi", "full"), ("full", "count"), ("full", "reuse"), ("full", "minimal"),
         ("reuse", "minimal"), ("count", "minimal"))
SIZES = (0, 1, 4, 15, 16, 17, 30, 31, 32, 33, 63, 64, 65, 1024, 8191)


@dataclass(frozen=True)
class Caller(New):
    @property
    def text(self):
        return New(self.task, SHAPES[self.mode]).text

    def generate(self):
        return New(self.task, SHAPES[self.mode]).generate()


def workload(task):
    sample = problem(task)
    sample.kernels = {mode: Caller(task, mode) for mode in SHAPES}
    sample.pairs = PAIRS
    sample.samples.clear()
    rng = Random(201685)
    for n in SIZES:
        xs = [rng.getrandbits(64) for _ in range(n)]
        sample.samples[str(n)] = (xs, [answer(task, x) for x in xs], 4194304 // max(8, n))
    return sample


def compile_one(folder, tool, kernel, sanitize, host):
    if kernel.mode != "small":
        host = b"#define NOVA\n" + host
    if kernel.mode in ("reuse", "minimal"):
        host = b"#define REUSE\n" + host
    if kernel.mode in ("count", "minimal"):
        host = b"#define COUNT_ONLY\n" + host
    return build(folder, tool, kernel, sanitize, host, object_flags=OPTIONS)


class Boundary(Scalar):
    builder = staticmethod(compile_one)

    def metadata(self, cpu):
        return dict(super().metadata(cpu), object_flags=OPTIONS)

    def prepare(self, tmp, *args):
        paths, builds = super().prepare(tmp, *args)
        for t in self.cases:
            for cc in ("gcc", "clang"):
                assert len({b["obj"] for b in builds if b["case"] == t and b["tool"] == cc
                            and SHAPES[b["mode"]] == "prefix32"}) == 1
        return paths, builds

    def replay(self, root):
        assert json.loads((root / "env.json").read_text())["object_flags"] == OPTIONS
        return super().replay(root)


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    print("task cc n", *(b + "/" + a for a, b in PAIRS), "share")
    for t in FORMULAS:
        for tool in ("gcc", "clang"):
            for n in SIZES:
                values = [ratios(groups[t, tool, str(n), a, b])[0] for a, b in PAIRS]
                full = values[1]
                share = (1 - values[7]) / (1 - 1 / full) if full > 1.05 else None
                print(t, tool, n, *(f"{v:.4f}" for v in values), "-" if share is None else f"{share:.3f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    run = Boundary({name: workload(name) for name in FORMULAS}, 201683 + opts.second, 24, CLIENT)
    cli(run, ROOT / ("caller2" if opts.second else "caller1"), report)
