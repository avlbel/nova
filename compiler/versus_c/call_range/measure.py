"""Array of prevalidated single-word records. No reinterpretation of usize arrays."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from impact.why.measure import LOOP
from trials.blind import oracle
from trials.blind.case import SEATS
from trials.blind.measure import vectors
from trials.blind.score import tables
from trials.pick.programs import DRIVER
from trials.repair.native import invoke
from versus_c.call_range.project import ProjectCompiler
from versus_c.residue.series import Study, Case

HERE = Path(__file__).resolve().parent
SEED = 191286
RECORD = "typedef struct { size_t f_word; } S_Box;\n"
ASSERT = '_Static_assert(sizeof(S_Box)==sizeof(size_t),"one word per box");\n'
BRIDGE = (
    ASSERT
    + """
void batch(size_t n, S_Box *a, size_t *out) {
    Array_0_Box xs={.data=a,.len=n};
    Array_0_usize ys={.data=out,.len=n};
    if (fn_classes(&xs, &ys) != n) abort();
}
"""
)
TYPED = LOOP.replace("&Array<usize>", "&Array<Box>").replace("rule(xs[i])", "rule(xs[i].word)")


def driver():
    raw = DRIVER.read_text()
    assert raw.count("void batch(size_t n, size_t *a") == 2 and raw.count("size_t *a = calloc") == 1
    text = raw.replace("#ifdef GOOSE", RECORD + ASSERT + "#ifdef GOOSE", 1)
    text = text.replace("void batch(size_t n, size_t *a", "void batch(size_t n, S_Box *a")
    text = text.replace(
        "size_t *a = calloc(n+1, 8), *backup",
        "S_Box *a = calloc(n+1,sizeof(S_Box));\n    size_t *backup",
    )
    assert text.count("|| a[n] ||") == 1
    text = text.replace("|| a[n] ||", "|| a[n].f_word ||")
    return text.encode()


def nova(expr, high):
    return (
        f"""struct Box {{
    word: int[0..{high}]
}}
fn rule(x: usize) -> usize {{
return {expr}
}}
"""
        + TYPED
    )


def manual(expr, cpp=False):
    begin = 'extern "C" ' if cpp else ""
    qualifier = "" if cpp else "restrict "
    return (
        "#include <stddef.h>\n"
        + RECORD
        + f"""{begin}void batch(size_t n, S_Box *{qualifier}a, size_t *{qualifier}out) {{
    for (size_t i=0;i<n;++i) {{
        size_t x=a[i].f_word;
        out[i]={expr};
    }}
}}
"""
    )


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    def generate(self):
        if self.mode in ("c", "cpp", "unmasked"):
            return self.text
        c = (ProjectCompiler if self.mode == "project" else Compiler)(self.text)
        code = c.build(True)
        if self.mode == "project":
            assert len(c.uses) == 1 and c.uses[0].owner == "classes"
        return code + BRIDGE


def first():
    _, grades = tables()
    result = {}
    for m in "ABC":
        (code,) = {
            p for (s, k), (p, ok) in grades.items() if k == "first" and ok and SEATS[s][2] == m
        }
        result[m] = code
    return result


def verify(high, expected, exe, kernel):
    for xs in ([], [0], [1], [high], [0, high, high - 1, high // 2, 1]):
        assert invoke(exe, xs)[0] == [expected(x) for x in xs]
    for i in range(0, high + 1, 32768):
        xs = list(range(i, min(high + 1, i + 32768)))
        assert invoke(exe, xs)[0] == [expected(x) for x in xs]


def group(high, raw, explicit, masked, unmasked, expected, inputs, reps):
    source = nova(raw, high)
    kernels = {
        "c": Kernel(manual(masked), "c"),
        "cpp": Kernel(manual(masked, True), "cpp"),
        "unmasked": Kernel(manual(unmasked), "unmasked"),
        "base": Kernel(source, "base"),
        "project": Kernel(source, "project"),
        "explicit": Kernel(nova(explicit, high), "explicit"),
    }
    pairs = tuple(("c", k) for k in kernels) + (("base", "project"),)
    samples = {name: (xs, [expected(x) for x in xs], reps) for name, xs in inputs.items()}
    return Case(kernels, samples, pairs, partial(verify, high, expected))


def suite():
    unmasked = {"A": "32768 + (x & ~(size_t)504)", "B": "9 + x * 37", "C": "((x + 23) / 24) * 24"}
    explicit = {
        "A": "x % 32768 / 512 * 512 + x % 8 + 32768",
        "B": "x % 65536 * 37 + 9",
        "C": "(x % 32768 + 23) / 24 * 24",
    }
    rng = Random(SEED)
    cases = {}
    for m, code in first().items():
        cases[m] = group(
            oracle.MAXIMA[m],
            code,
            explicit[m],
            oracle.FORMULA[m],
            unmasked[m],
            partial(oracle.expected, m),
            vectors(oracle, m, rng, False),
            4096,
        )
    return Study(cases, SEED, 40, driver())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    suite().cli(HERE / "native")
