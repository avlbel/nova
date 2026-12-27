"""One fixed Clang vector-width request on invoice, with the original C as control."""

import argparse
import json
from statistics import median
import sys

from study import DRIVER, HERE, Kernel, Pilot, build, cli, compile_app, ratios
from tuned import OPTIONS, controls

WIDE = ["-mllvm", "-force-vector-width=4"]
PAIRS = (("c", "c"), ("c", "wide"), ("wide", "blood"), ("wide", "nova"), ("wide", "both"),
         ("c", "narrow"), ("wide", "narrow"), ("narrow", "blood"))


def invoice():
    sample = controls("invoice")
    del sample.kernels["scalar"]
    sample.kernels["wide"] = Kernel(sample.kernels["c"].text, "wide")
    c = sample.kernels["c"].text
    numerator = "(due * 7 + 50)"
    assert c.count(numerator + " / 100") == 1
    assert 65535 * 511 * 7 + 50 < 2**32
    smaller = c.replace(numerator, "(unsigned int)" + numerator)
    sample.kernels["narrow"] = Kernel(smaller, "narrow")
    sample.pairs = PAIRS
    return sample


def compile_width(folder, tool, kernel, sanitize, host):
    assert tool == "clang"
    if kernel.mode == "blood":
        return compile_app(folder, tool, kernel, sanitize, host)
    if kernel.mode in ("nova", "both"):
        host = b"#define NOVA\n" + host
    flags = OPTIONS if kernel.mode in ("c", "narrow") else OPTIONS + WIDE
    return build(folder, tool, kernel, sanitize, host, object_flags=flags)


class Width(Pilot):
    builder = staticmethod(compile_width)
    options = OPTIONS

    def programs(self):
        for key, kernel in super().programs():
            if key[1] == "clang":
                yield key, kernel

    def schedule(self):
        position = 0
        for row in super().schedule():
            if row["position"] == 0:
                position = 0
            if row["tool"] == "clang":
                yield dict(row, position=position)
                position += 1

    def metadata(self, cpu):
        return dict(super().metadata(cpu), width=WIDE)

    def replay(self, root):
        assert json.loads((root / "env.json").read_text())["width"] == WIDE
        return super().replay(root)


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    for a, b in PAIRS:
        rows = [g for (*_, x, y), g in groups.items() if (x, y) == (a, b)]
        values = [ratios(g)[0] for g in rows]
        peak = max(row[4] for g in rows for row in g)
        print(a, b, f"{min(values):.4f} {median(values):.4f} {max(values):.4f}", peak)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    study = Width({"invoice": invoice()}, 201673 + opts.second, 24, DRIVER)
    cli(study, HERE / ("width2" if opts.second else "width1"), report)
