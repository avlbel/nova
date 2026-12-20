"""CLI-only Nova builds. The two independent results must both survive."""

from dataclasses import dataclass
from pathlib import Path
from random import Random
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from generalization.oracle import model
from trials.repair.native import invoke
from versus_c.records.controls import measure, band, inspect
from versus_c.records.report import table
from versus_c.residue.series import Case, Study

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SEED = 201244
MAX = 2**64 - 1
SIZES = {31: (8, 65536), 1024: (128, 8192), 8191: (1024, 1024)}
RATES = {"light": 64, "busy": 8}
KEYS = tuple(f"{n}-{rate}" for n in SIZES for rate in RATES)
TREE = (ROOT / "generalization/tree.nova").read_text()
REPORT = (ROOT / "versus_c/propagate/work.nova").read_text()
SOURCE = TREE + "\n" + REPORT
MODES = {
    "plain": ("--no-compact",),
    "base": (),
    "ir": ("--opt-ir", "--no-compact"),
    "both": ("--opt-ir",),
    "unpacked": ("--opt-ir", "--no-ir-pack"),
    "checked": ("--opt-ir", "--no-ir-eliminate"),
}
PEERS = ("cpp", "rust", "go", "goose")
BRIDGE = """
void batch(size_t len,size_t *restrict xs,size_t *restrict dst) {
    Array_0_usize weights={.len=194,.data=xs+3}, events={.len=len-197,.data=xs+197};
    dst[0]=fn_run(xs[0],xs[1],xs[2]);
    dst[1]=fn_report(&events,&weights);
}
"""


def emit(path, mode):
    return sp.check_output(
        [sys.executable, "-S", ROOT / "nova01.py", "--library", "--emit-c", *MODES[mode], path],
        text=True,
        timeout=30,
    )


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    def generate(self):
        if self.mode not in MODES:
            return self.text
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "mixed.nova"
            path.write_text(self.text)
            return emit(path, self.mode) + BRIDGE


def apps():
    programs = {key: Kernel(SOURCE, key) for key in MODES}
    c = (HERE / "mixed.c").read_text()
    for mode in ("c", "cpp", "two"):
        programs[mode] = Kernel(("#define TWO_PASSES\n" if mode == "two" else "") + c, mode)
    for mode, ext in (("go", "go"), ("rust", "rs"), ("goose", "goose")):
        programs[mode] = Kernel((HERE / ("mixed." + ext)).read_text(), mode)
    return programs


def batch(steps, seed, width, weights, events):
    assert 1 <= width <= 4096 and 0 <= steps <= 32768 and 0 <= seed <= 2147483647
    assert len(weights) == 194 and len(events) + 197 <= 32768
    xs = [steps, seed, width] + weights + events
    value = sum(weights[3 * (x % 65) + 1] for x in events)
    assert 0 <= value <= MAX
    return xs, [model("tree", steps, seed, width), value] + [MAX] * (len(xs) - 2)


def samples():
    result = {}
    for n, (width, reps) in SIZES.items():
        rng = Random(SEED + n)
        weights = [rng.randrange(10000) for _ in range(194)]
        block = [rng.getrandbits(64) for _ in range(max(8, n // 8))]
        rows = (block * (n // len(block) + 1))[:n]
        orders = {
            "repeat": rows,
            "shuffle": rng.sample(rows, n),
            "grouped": sorted(rows, key=lambda x: x % 65),
        }
        for rate, divisor in RATES.items():
            for order, events in orders.items():
                result[f"{n}-{rate}-{order}"] = (
                    *batch(1 + n // divisor, 2731, width, weights, events),
                    reps,
                )
    return result


def verify(exe, kernel):
    rng = Random(SEED)
    for n in (0, 1, 2, 7, 31, 64, 65, 194, 8191, 32571):
        events = ([0, 64, 65, MAX] + [rng.getrandbits(64) for _ in range(n)])[:n]
        weights = [i * 101 for i in range(194)]
        for width, steps in ((1, 0), (1, 33), (19, n), (4096, 23)):
            xs, want = batch(steps, 2147483647, width, weights, events)
            assert invoke(exe, xs, 3)[0] == want, (kernel.mode, n, width, steps)


def suite():
    pairs = (
        (("c", "c"), ("base", "base"), ("c", "two"))
        + tuple((k, "both") for k in ("plain", "base", "ir", "checked", "unpacked", "c", "two"))
        + tuple(("c", k) for k in PEERS)
    )
    return Study({"mixed": Case(apps(), samples(), pairs, verify)}, SEED, 40)


def verdict(study, root):
    table(study, root, ("both",), sizes=KEYS, verbose="--details" in sys.argv)
    groups = study.replay(root)
    controls = []
    for tool in ("gcc", "clang"):
        for key in KEYS:

            def check(a):
                return measure(groups, "mixed", tool, key, a, "both")

            selftest = measure(groups, "mixed", tool, key, "base", "base")
            controls += selftest[0]
            nova = all(max(r) <= 1.1 and mem <= 32768 for r, _, mem in map(check, ("base", "ir")))
            strong = nova and all(
                max(r) <= 1.1 and mem <= 32768 for r, _, mem in map(check, ("c", "two"))
            )
            gain, sub, _ = check("base")
            print(
                "full",
                tool,
                key,
                "nova",
                nova,
                "strong",
                strong,
                "saving",
                max(gain) <= 0.9 and max(sub) < 1,
                *(
                    a + " " + band(check(a)[0])
                    for a in ("base", "ir", "c", "two", "checked", "unpacked")
                ),
            )
    print("base self", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "native"
    if "--verdict" in sys.argv:
        verdict(suite(), root)
    elif "--machine" in sys.argv:
        inspect(suite(), root if "--match" in sys.argv else None, skip=PEERS)
    else:
        suite().cli(root)
