"""Factor the price of descriptor reads and an output check on two fixed loops."""

import argparse
from dataclasses import dataclass
import json
from random import Random
import re
from statistics import median
import sys
from types import SimpleNamespace

from batch import Batch, HERE, HOST, Scalar, case, cli, edge_inputs, invoke, model, program, ratios, source
from binding import compile_one, PIE

TASKS = ("invoice", "branch")
MODES = ("c", "original", "snapshot", "guard", "both")
PAIRS = tuple(("c", m) for m in MODES) + tuple(("original", m) for m in MODES[2:])
HEAD = "size_t fn_work(Array_0_usize * v_a, Array_0_usize * v_out) {\n"


def example(name, mode):
    assert name in (*TASKS, "overflow") and mode in MODES
    if mode == "c":
        assert name in TASKS
        return source(name, "c").replace("size_t fn_work", "static size_t charge") + """
void fn_work(size_t n, size_t *a, size_t *out) {
    for (size_t i = 0; i < n; ++i) out[i] = charge(a[i]);
}
"""
    old = source("invoice", "nova").replace("fn work", "fn charge")
    helper = ("fn charge(x:usize)->usize { return x + 1 }\n" if name == "overflow"
              else source(name, "nova").replace("fn work", "fn charge"))
    assert program("nova").startswith(old)
    return helper + program("nova")[len(old):]


@dataclass(frozen=True)
class Fixed:
    name: str
    mode: str

    @property
    def text(self):
        return example(self.name, self.mode)

    @property
    def backend(self):
        return self.mode

    def generate(self):
        # This controlled experiment has no external source input. Only the
        # three fixtures above have a single i < a.len loop writing out[i].
        if self.mode == "c":
            return self.text
        c = Batch(self.text, "nova").generate()
        if self.mode == "original":
            return c
        prefix, body = c.split(HEAD)
        assert body.endswith("}\n")
        original = body[:-2]
        assert original.count("index_of(") == original.count("fn_charge(") == 1
        fast = original
        if self.mode in ("guard", "both"):
            fast, count = re.subn(
                r'index_of\((t[0-9]+),\(\*v_out\)\.len,"[0-9]+:9"\)', r'\1', fast
            )
            assert count == 1
        if self.mode in ("snapshot", "both"):
            declarations = []
            for desc in ("a", "out"):
                for member, typ in (("len", "size_t"), ("data", "size_t *")):
                    read, name = f"(*v_{desc}).{member}", f"saved_{desc}_{member}"
                    if read in fast:
                        assert fast.count(read) == 1
                        fast = fast.replace(read, name)
                        declarations.append(f"{typ} {name} = {read};\n")
            fast = "".join(declarations) + fast
        if self.mode in ("guard", "both"):
            fast = "if (v_a->len <= v_out->len) {\n" + fast + "}\n" + original
        return prefix + HEAD + fast + "}\n"


def problem(task):
    sample = case(task)
    sample.kernels = {mode: Fixed(task, mode) for mode in MODES}
    sample.pairs = PAIRS
    for label, (xs, ys, reps) in sample.samples.items():
        sample.samples[label] = (xs, ys, reps * 4)

    def verify(exe, kernel):
        assert invoke(exe, [])[0] == []
        rng = Random(201661)
        for xs in (edge_inputs(), [rng.getrandbits(64) for _ in range(32768)]):
            assert invoke(exe, xs)[0] == [model(task, x) for x in xs]

    sample.verify = verify
    return sample


def compile_app(folder, tool, kernel, sanitize, host):
    mode = "c_pie" if kernel.mode == "c" else "nova_pie"
    request = SimpleNamespace(mode=mode, text=kernel.text, generate=kernel.generate)
    result = compile_one(folder, tool, request, sanitize, host)
    result["mode"] = kernel.mode
    return result


class Fields(Scalar):
    builder = staticmethod(compile_app)

    def metadata(self, cpu):
        env = super().metadata(cpu)
        env.update(object_flags=PIE)
        return env

    def replay(self, root):
        assert json.loads((root / "env.json").read_text())["object_flags"] == PIE
        return super().replay(root)


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    print("task tool a b min median worst peak_KiB")
    for task in TASKS:
        for tool in ("gcc", "clang"):
            for a, b in PAIRS:
                rows = [g for (t, cc, _, x, y), g in groups.items()
                        if (t, cc, x, y) == (task, tool, a, b)]
                values = [ratios(g)[0] for g in rows]
                peak = max(row[4] for g in rows for row in g)
                print(task, tool, a, b,
                      f"{min(values):.4f} {median(values):.4f} {max(values):.4f}", peak)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    study = Fields({t: problem(t) for t in TASKS}, 201667 + opts.second, 24, HOST)
    cli(study, HERE / ("fields2" if opts.second else "fields1"), report)
