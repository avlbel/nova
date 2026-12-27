"""Loop shape × operand width. Substitutions apply only to the closed fixtures here."""
import argparse
from dataclasses import dataclass
from pathlib import Path
from random import Random
import re
from statistics import median
import subprocess as sp
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "blood"))
from study import DRIVER, Kernel, Pilot, PIE, build, cli, compile_app, ratios, workload
from tuned import OPTIONS
from fields import HEAD, example
from batch import ABI, edge_inputs, invoke, model, program
from kernels import render, source

RGB = """    let red = x % 256;
    let green = x / 256 % 256;
    let blue = x / 65536 % 256;
    return (299 * red + 587 * green + 114 * blue + 500) / 1000;"""
TASKS = ("invoice", "rgb", "branch")
LOOPS = ("original", "both", "prefix")
WIDE = dict(invoice=("(due * 7 + 50)", 100),
            rgb=("(299 * red + 587 * green + 114 * blue + 500)", 1000))


def oracle(name, x):
    if name != "rgb":
        return model(name, x)
    r, g, b = x.to_bytes(8, "little")[:3]
    return (sum(c * w for c, w in zip((r, g, b), (299, 587, 114))) + 500) // 1000


def substitute(mode, body):
    old = source("invoice", mode).split("{\n", 1)[1].split("\n}", 1)[0]
    new = render(body, mode).split("{\n", 1)[1].split("\n}", 1)[0]
    text = program(mode)
    assert text.count(old) == 1
    return text.replace(old, new)


def rgb(mode):
    return substitute(mode, RGB)


def fixture(task):
    if task == "zero":
        return example("overflow", "original").replace("x + 1", "70 / x")
    return rgb("nova") if task == "rgb" else example(task, "original")


def manual(task, mode):
    c = rgb("c") if task == "rgb" else program("c", task)
    if mode == "c":
        return c
    if task in WIDE:
        expr, d = WIDE[task]
        assert c.count(f"{expr} / {d}") == 1
        c = c.replace(expr, "(unsigned int)" + expr)
    if mode == "abi":
        return descriptors(c)
    assert mode == "small"
    return c


def descriptors(c):
    return ABI + "#include <stdlib.h>\n" + c.split("void fn_work(")[0] + """
size_t fn_work(Array_0_usize *src, Array_0_usize *dst) {
    size_t n = src->len, m = dst->len;
    size_t *a = src->data, *out = dst->data;
    if (m < n) abort();
    for (size_t i = 0; i < n; ++i) out[i] = charge(a[i]);
    return n;
}
"""


def shorten(unit, d):
    # The only eligible operation in these two fixtures is the last divide.
    pat = rf"(size_t t\d+ = )(t\d+) / (\(\(size_t\)UINT64_C\({d}\)\));"
    result, count = re.subn(pat, r"\1(uint32_t)(\2) / (uint32_t)(\3);", unit)
    assert count == 1
    return result


def reshape(unit, mode):
    if mode == "original":
        return unit
    header, body = unit.split(HEAD)
    assert body.endswith("}\n") and body.count("fn_charge(") == 1
    original = body[:-2]
    [site] = re.findall(r'index_of\(t\d+,\(\*v_out\)\.len,"(\d+:9)"\)', body)
    assert site
    if mode == "prefix":
        body = """size_t n = v_a->len, m = v_out->len;
size_t *src = v_a->data, *dst = v_out->data;
size_t limit = n < m ? n : m;
for (size_t i = 0; i < limit; ++i) {
    dst[i] = fn_charge(src[i]);
}
if (limit < n) {
    (void)fn_charge(src[limit]);
    (void)index_of(limit, m, "SITE");
}
return n;
""".replace("SITE", site)
    else:
        assert mode == "both"
        fast, count = re.subn(r'index_of\((t\d+),\(\*v_out\)\.len,"\d+:9"\)', r'\1', original)
        assert count == 1
        declarations = []
        for desc in ("a", "out"):
            for member, typ in (("len", "size_t"), ("data", "size_t *")):
                read, name = f"(*v_{desc}).{member}", f"saved_{desc}_{member}"
                if read in fast:
                    assert fast.count(read) == 1
                    fast = fast.replace(read, name)
                    declarations.append(f"{typ} {name} = {read};\n")
        body = "if (v_a->len <= v_out->len) {\n" + "".join(declarations) + fast + "}\n" + original
    return header + HEAD + body + "}\n"


@dataclass(frozen=True)
class Variant:
    task: str
    mode: str

    @property
    def backend(self):
        return self.mode

    @property
    def text(self):
        return manual(self.task, self.mode) if self.mode in ("c", "small", "abi") else fixture(self.task)

    def generate(self):
        if self.mode in ("c", "small", "abi"):
            return self.text
        c = Kernel(self.text, "nova").generate()
        if self.mode.endswith("32"):
            c = shorten(c, WIDE[self.task][1])
        return reshape(c, self.mode.removesuffix("32"))


def samples(task):
    base = workload("invoice" if task == "rgb" else task)
    rng = Random(201688)
    for label, (xs, _, reps) in list(base.samples.items()):
        base.samples[label] = xs, [oracle(task, x) for x in xs], reps
        if label.endswith("-cycle"):
            fresh = [rng.getrandbits(64) for _ in xs]
            base.samples[f"{len(xs)}-fresh"] = fresh, [oracle(task, x) for x in fresh], reps

    def verify(exe, kernel):
        rng = Random(201661)
        for xs in ([], edge_inputs(), [rng.getrandbits(64) for _ in range(32768)]):
            assert invoke(exe, xs)[0] == [oracle(task, x) for x in xs], (task, kernel.mode)

    base.verify = verify
    return base


def matrix(task, tuned):
    base = samples(task)
    modes = ["c", "abi", *LOOPS]
    pairs = [("c", "c"), ("c", "abi"), ("original", "both"),
             ("original", "prefix"), ("both", "prefix")]
    if task in WIDE:
        modes += ["small", *(shape + "32" for shape in LOOPS)]
        pairs += [("c", "small"), ("small", "abi"), ("both32", "prefix32")]
        pairs += [(m, m + "32") for m in LOOPS]
        pairs += [("original", m + "32") for m in ("both", "prefix")]
        pairs += [("small", m) for m in modes if m not in ("c", "abi", "small")]
    pairs += [("c", m) for m in modes if m not in ("c", "abi", "small")]
    keep = {}
    if not tuned:
        keep = ({m: Kernel(rgb(m), m) for m in ("cpp", "rust", "goose")} if task == "rgb"
                else {m: k for m, k in base.kernels.items() if m not in ("c", "nova")})
        pairs += [("c", m) for m in keep]
    base.kernels = {m: Variant(task, m) for m in modes} | keep
    base.pairs = tuple(pairs)
    return base


class Matrix(Pilot):
    def builder(self, folder, tool, kernel, sanitize, host):
        if not isinstance(kernel, Variant):
            return dict(compile_app(folder, tool, kernel, sanitize, host), code_bytes=0)
        if kernel.mode not in ("c", "small"):
            host = b"#define NOVA\n" + host
        result = build(folder, tool, kernel, sanitize, host, object_flags=self.options)
        sections = sp.check_output(["size", "-A", folder / "work.o"], text=True)
        text = sum(int(s.split()[1]) for s in sections.splitlines() if s.startswith(".text"))
        assert text > 0
        result["code_bytes"] = text
        return result


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    print("case cc a b min median max peak_KiB")
    for t, cc, a, b in sorted({(t, cc, a, b) for t, cc, _, a, b in groups}):
        rows = [g for (u, tool, _, x, y), g in groups.items() if (u, tool, x, y) == (t, cc, a, b)]
        values = [ratios(g)[0] for g in rows]
        print(t, cc, a, b, f"{min(values):.4f} {median(values):.4f} {max(values):.4f}",
              max(row[4] for g in rows for row in g))


def study(tuned, second):
    sample = Matrix({t: matrix(t, tuned) for t in TASKS}, 201675 + 2 * tuned + second, 24, DRIVER)
    sample.options = OPTIONS if tuned else PIE
    return sample


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--tuned", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    name = ("tuned" if opts.tuned else "base") + str(1 + opts.second)
    cli(study(opts.tuned, opts.second), ROOT / name, report)
