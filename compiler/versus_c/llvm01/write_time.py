"""In-place word updates, with whole-buffer verification on every invocation."""

from array import array
import os
from random import Random
import subprocess as sp

import runtime
import read_kernels as rk
import read_time
from versus_c.llvm01 import write

SEED = 201318
TASKS = ("reflect", "select", "reverse")
ORDERS = ("random", "sorted", "alternating")
DRIVER = (
    (runtime.HERE / "write_driver.c")
    .read_text()
    .replace('#include "array_abi.h"', rk.HEADER)
    .encode()
)


def source(task, mode):
    reverse = task == "reverse"
    limit = "n / 2" if reverse else "n"
    body = {
        "reflect": "a[i] = 65535 - x;",
        "select": "if x < 32768 { a[i] = 32767 - x; }",
        "reverse": "let j = n - 1 - i;\n        a[i] = a[j];\n        a[j] = x;",
    }[task]
    if mode in ("c", "cpp", "checked"):
        header = rk.HEADER
        if mode == "cpp":
            header = (
                header.replace("_Static_assert", "static_assert").replace(
                    "_Alignof", "alignof"
                )
                + 'extern "C"\n'
            )
        body = body.replace("if x < 32768", "if (x < 32768)").replace(
            "let j", "size_t j"
        )
        if mode == "checked":
            assert task == "reflect"
            body = "if (x > 65535) abort(); " + body
        return (
            "#include <stdlib.h>\n"
            + header
            + f"""size_t fn_work(Array_0_usize *input) {{
    size_t n=input->len, *a=input->data;
    for (size_t i=0;i<{limit};++i) {{
        size_t x=a[i];
        {body}
    }}
    return n;
}}
"""
        )
    if mode == "rust":
        loop = (
            """let (left, right) = a.split_at_mut(n / 2);
    for (x,y) in left.iter_mut().zip(right.iter_mut().rev()) {
        std::mem::swap(x,y);
    }"""
            if reverse
            else f"""for i in 0..{limit} {{
        let x=a[i];
        {body}
    }}"""
        )
        return f"""#[repr(C)]
pub struct Frame {{ stack: *const (), mark: usize, level: usize }}
#[repr(C)]
pub struct Array {{ frame: Frame, len: usize, data: *mut usize }}

#[no_mangle]
pub unsafe extern "C" fn fn_work(input: &mut Array) -> usize {{
    let n=input.len;
    let a=std::slice::from_raw_parts_mut(input.data,n);
    {loop}
    n
}}
"""
    if mode == "goose":
        return f"""export fn apply(a: u64[:]) -> i64 {{
    let n = a.len;
    var i: i64 = 0;
    while i < {limit} {{
        let x = a[i];
        {body}
        i += 1;
    }}
    return n;
}}
fn main() {{}}
"""
    return f"""fn work(a: &mut Array<usize>) -> usize {{
    let n = a.len
    var i: usize = 0
    while i < {limit} {{
        let x = a[i]
        {body.replace(";", "")}
        i = i + 1
    }}
    return n
}}
"""


class Kernel(rk.Kernel):
    def generate(self):
        if self.mode == "llvm":
            return write.lower(self.text)
        return super().generate()


def model(task, xs):
    if task == "reverse":
        return xs[::-1]
    if task == "reflect":
        return array("Q", (x ^ 65535 for x in xs))
    assert task == "select"
    return array("Q", ((x ^ 32767) if x < 32768 else x for x in xs))


def invoke(exe, xs, reps):
    p = sp.run(
        [exe, str(len(xs)), str(reps)],
        input=xs.tobytes(),
        cwd=exe.parent,
        capture_output=True,
        timeout=30,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )
    assert not p.returncode and not p.stderr, (exe, p.returncode, p.stderr[:500])
    raw = array("Q", p.stdout)
    assert len(raw) == len(xs) + 2 and min(raw[:2]) > 0
    return raw[2:], raw[0], raw[1]


def workload(task):
    modes = tuple(m for m in rk.MODES if task == "reflect" or m != "checked")
    kernels = {m: Kernel(source(task, m), m) for m in modes}
    pairs = tuple(("c", m) for m in modes) + tuple(
        (m, "llvm") for m in ("gcc", "clang", "llvm", "goose")
    )
    rng = Random(SEED)
    samples = {}
    for n, reps in zip(rk.SIZES, (65536, 512, 16), strict=True):
        # Balance each side exactly, including the small array.
        seq = [rng.getrandbits(15) + ((j % 2) << 15) for j in range(n)]
        shuffle = seq.copy()
        rng.shuffle(shuffle)
        for label, values in zip(ORDERS, (shuffle, sorted(seq), seq), strict=True):
            xs = array("Q", values)
            ys = model(task, xs)
            assert model(task, ys) == xs
            samples[f"{n}-{label}"] = xs, ys, reps

    def verify(exe, kernel):
        for words in (
            [],
            [0],
            [65535],
            [1, 2],
            [0, 32767, 32768, 65535, 1],
            [9, 9, 9],
            list(range(256)),
        ):
            xs = array("Q", words)
            assert invoke(exe, xs, 2)[0] == model(task, xs)

    return rk.Case(kernels, samples, pairs, verify)


class Writes(runtime.Scalar):
    invoke = staticmethod(invoke)


def report(groups):
    read_time.report(groups, orders=ORDERS, candidates=dict.fromkeys(TASKS, ("llvm",)))
    for k, g in sorted(groups.items()):
        if k[3] == k[4] and abs(read_time.ratios(g)[0] - 1) > 0.05:
            print("noise", k, round((read_time.ratios(g)[0] - 1) * 100, 2))


if __name__ == "__main__":
    study = Writes({t: workload(t) for t in TASKS}, SEED, 32, DRIVER)
    runtime.cli(study, runtime.HERE / "writes", report)
