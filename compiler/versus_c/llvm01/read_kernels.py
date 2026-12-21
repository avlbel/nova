"""Whole-array scan fixtures with a Python model independent of Nova."""

from array import array
from dataclasses import dataclass
import os
from random import Random
import subprocess as sp

from runtime import HERE
from ir01 import optimize
from versus_c.llvm01.borrow import lower
from versus_c.residue.series import Case

SEED, ROUNDS = 201301, 32
TOP = 2**64 - 1
SIZES = (31, 4096, 131071)
ORDERS = ("cycle", "random", "sorted")
TASKS = ("maximum", "count", "sum", "gather")
MODES = ("c", "checked", "cpp", "rust", "goose", "gcc", "clang", "llvm")
BASES = ("c", "gcc", "clang")
HEADER = (HERE / "array_abi.h").read_text()
DRIVER = (
    (HERE / "read_driver.c")
    .read_text()
    .replace('#include "array_abi.h"', HEADER)
    .encode()
)

BODY = {
    "maximum": "if x > total { total = x; }",
    "count": "if x % 11 == 0 { total = total + 1; }",
    "sum": "total = total + x % 256;",
    "gather": "let y = xs[x % n];\n        if y > total { total = y; }",
}
REPS = {
    "maximum": (131072, 1024, 32),
    "count": (65536, 512, 16),
    "sum": (131072, 1024, 32),
    "gather": (32768, 256, 8),
}


def oracle(task, xs):
    if task == "maximum":
        return max(xs, default=0)
    if task == "count":
        return sum(divmod(x, 11)[1] == 0 for x in xs)
    if task == "sum":
        return sum(x & 255 for x in xs)
    assert task == "gather"
    return max((xs[divmod(x, len(xs))[1]] for x in xs), default=0)


def source(task, mode):
    return render(task, mode, BODY[task])


def render(task, mode, body):
    if mode in ("c", "checked", "cpp"):
        body = body.replace("let y", "size_t y")
        for cond in ("x > total", "y > total", "x % 11 == 0"):
            body = body.replace("if " + cond, "if (" + cond + ")")
        if mode == "checked":
            for value in ("1", "x % 256", "x % 251", "x % 199"):
                body = body.replace(
                    "total = total + " + value + ";",
                    "if (__builtin_add_overflow(total, "
                    + value
                    + ", &total)) abort();",
                )
        header = HEADER
        if mode == "cpp":
            header = header.replace("_Static_assert", "static_assert").replace(
                "_Alignof", "alignof"
            )
            header += 'extern "C"\n'
        return (
            "#include <stdlib.h>\n"
            + header
            + """size_t fn_work(Array_0_usize *input) {
    const size_t *xs = input->data;
    size_t n = input->len, total = 0;
    for (size_t i = 0; i < n; ++i) {
        size_t x = xs[i];
        """
            + body
            + """
    }
    return total;
}
"""
        )
    if mode == "rust":
        n = "    let n = xs.len();\n" if task == "gather" else ""
        return (
            """#[repr(C)]
pub struct Frame { stack: *const (), mark: usize, level: usize }
#[repr(C)]
pub struct Array { frame: Frame, len: usize, data: *const usize }

#[no_mangle]
pub unsafe extern "C" fn fn_work(input: &Array) -> usize {
    let xs = std::slice::from_raw_parts(input.data, input.len);
"""
            + n
            + """    let mut total: usize = 0;
    for &x in xs {
        """
            + body
            + """
    }
    total
}
"""
        )
    if mode == "goose":
        # Goose indexes slices by i64, data are u64. The remainder is < n.
        body = body.replace("xs[x % n]", "xs[(x % (n as u64)) as i64]")
        return (
            """export fn apply(xs: const u64[:]) -> u64 {
    let n = xs.len;
    var total: u64 = 0;
    var i: i64 = 0;
    while i < n {
        let x = xs[i];
        """
            + body
            + """
        i += 1;
    }
    return total;
}
fn main() {}
"""
        )
    return (
        """fn work(xs: &Array<usize>) -> usize {
    let n = xs.len
    var total: usize = 0
    var i: usize = 0
    while i < n {
        let x = xs[i]
        """
        + body.replace(";", "")
        + """
        i = i + 1
    }
    return total
}
"""
    )


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    @property
    def backend(self):
        return "llvm" if self.mode == "multiple" else self.mode

    def generate(self):
        if self.backend == "llvm":
            return lower(self.text, library=True, multiple=self.mode == "multiple")
        if self.mode in ("gcc", "clang"):
            return optimize(self.text, compact=True, library=True)[0].build(True)
        return self.text


def invoke(exe, xs, reps=1):
    p = sp.run(
        [exe, str(len(xs)), str(reps)],
        cwd=exe.parent,
        input=xs.tobytes(),
        capture_output=True,
        timeout=30,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )
    assert not p.returncode and not p.stderr, (exe, p.returncode, p.stderr[:500])
    answer, ns, peak = map(int, p.stdout.split())
    assert ns > 0 and peak > 0
    return [answer], ns, peak


def inputs():
    rng = Random(SEED)
    values = [0, 1, 2, 10, 11, 12, 22, 255, 256, 257, TOP - 1, TOP]
    values.extend(rng.getrandbits(64) for _ in range(31 - len(values)))
    for n in SIZES:
        seq = [values[i % 31] for i in range(n)]
        shuffle = seq.copy()
        rng.shuffle(shuffle)
        for label, xs in zip(ORDERS, (seq, shuffle, sorted(seq)), strict=True):
            yield n, label, array("Q", xs)


def workload(
    task, *, modes=None, maker=Kernel, code=source, model=oracle, repeats=REPS
):
    modes = modes or (MODES + (("multiple",) if task == "count" else ()))
    pairs = tuple(("c", m) for m in modes) + tuple(
        (a, b)
        for a in ("gcc", "clang", "llvm")
        for b in modes
        if b == "llvm" or b not in MODES
    )
    kernels = {m: maker(code(task, m), m) for m in modes}
    samples = {
        f"{n}-{label}": (xs, [model(task, xs)], repeats[task][SIZES.index(n)])
        for n, label, xs in inputs()
    }

    def verify(exe, kernel):
        rng = Random(SEED + 1)
        for words in (
            [],
            [0],
            [TOP],
            [0, TOP, TOP - 1, 11, 256, 1, 0, 2],
            list(range(1024)),
            [rng.getrandbits(64) for _ in range(8192)],
        ):
            assert invoke(exe, array("Q", words), 3)[0] == [model(task, words)]

    return Case(kernels, samples, pairs, verify)
