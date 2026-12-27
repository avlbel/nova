"""Fresh workloads for the conditional AVX2 hypothesis in PLAN.md."""
import argparse
from dataclasses import dataclass
from random import Random
import sys

from loops import (
    DRIVER, Kernel, Matrix, OPTIONS, ROOT, Variant, cli, edge_inputs, invoke,
    build, descriptors, program, report, reshape, rgb, samples, shorten, substitute,
)

AVX = ["-O2", "-mavx2", "-fPIE"]
FORMULAS = {
    "level": ("(10000 * value + 32767)", 65535, 65536),
    "hours": ("(value + 3599)", 3600, 16777216),
}
PAIRS = (("c", "c"), ("c", "small"), ("small", "abi"), ("original", "prefix"),
         ("original", "original32"), ("original", "prefix32"), ("both32", "prefix32"),
         ("prefix", "prefix32"), ("c", "prefix32"), ("small", "prefix32"), ("abi", "prefix32"),
         ("c", "cpp"), ("c", "rust"), ("c", "goose"))


def body(name):
    expr, divisor, modulus = FORMULAS[name]
    return f"    let value = x % {modulus};\n    return {expr} / {divisor};"


def answer(name, x):
    if name == "level":
        q, r = divmod(10000 * (x & 65535), 65535)
        return q + (2 * r > 65535)
    assert name == "hours"
    q, r = divmod(x & 0xFFFFFF, 3600)
    return q + (r > 0)


@dataclass(frozen=True)
class New(Variant):
    @property
    def text(self):
        if self.mode not in ("c", "small", "abi"):
            return substitute("nova", body(self.task))
        expr = FORMULAS[self.task][0]
        c = substitute("c", body(self.task))
        if self.mode == "c":
            return c
        assert c.count(expr) == 1
        c = c.replace(expr, "(unsigned int)" + expr)
        if self.mode == "small":
            return c
        return descriptors(c)

    def generate(self):
        if self.mode in ("c", "small", "abi"):
            return self.text
        c = Kernel(self.text, "nova").generate()
        if self.mode.endswith("32"):
            c = shorten(c, FORMULAS[self.task][1])
        return reshape(c, self.mode.removesuffix("32"))


def problem(name):
    fresh = name in FORMULAS
    sample = samples("invoice" if fresh else name)
    kind = New if fresh else Variant
    sample.pairs = PAIRS
    sample.kernels = {m: kind(name, m) for m in
                      ("c", "small", "abi", "original", "prefix", "original32", "both32", "prefix32")}
    if fresh:
        for label, (xs, _, reps) in sample.samples.items():
            sample.samples[label] = xs, [answer(name, x) for x in xs], reps

        def verify(exe, kernel):
            rng = Random(201661)
            for xs in ([], edge_inputs(), [rng.getrandbits(64) for _ in range(32768)],
                       [3599, 3600, 3601, 65534, 65535, 65536, 16777215, 16777216]):
                assert invoke(exe, xs)[0] == [answer(name, x) for x in xs], kernel.mode

        sample.verify = verify
    for m in ("cpp", "rust", "goose"):
        text = substitute(m, body(name)) if fresh else rgb(m) if name == "rgb" else program(m)
        sample.kernels[m] = Kernel(text, m)
    return sample


class Run(Matrix):
    def builder(self, folder, tool, kernel, sanitize, host):
        if kernel.mode in ("cpp", "goose"):
            return dict(build(folder, tool, kernel, sanitize, host, object_flags=self.options), code_bytes=0)
        return super().builder(folder, tool, kernel, sanitize, host)


def study(tuned, second):
    names = tuple(FORMULAS) if tuned else ("invoice", "rgb", *FORMULAS)
    run = Run({t: problem(t) for t in names}, 201679 + 2 * tuned + second, 24, DRIVER)
    run.options = OPTIONS if tuned else AVX
    return run


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--tuned", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    name = ("haswell" if opts.tuned else "avx") + str(1 + opts.second)
    cli(study(opts.tuned, opts.second), ROOT / name, report)
