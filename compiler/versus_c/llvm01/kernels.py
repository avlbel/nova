"""Equivalent scalar kernels. Each call accepts any unsigned 64-bit word."""

from dataclasses import dataclass
from random import Random

from ir01 import optimize
from trials.repair.native import invoke
from versus_c.llvm01.scalar import lower
from versus_c.residue.series import Case

SEED, ROUNDS = 201292, 24
SIZES = (31, 1024, 8191)
ORDERS = ("cycle", "random", "sorted")
MODES = ("c", "cpp", "rust", "goose", "gcc", "clang", "llvm")
PAIRS = tuple(("c", m) for m in MODES) + (("gcc", "llvm"), ("clang", "llvm"))
TASKS = {
    "invoice": """    let price = x % 65536;
    let units = x / 65536 % 512;
    let discount = x / 33554432 % 512;
    let subtotal = price * units;
    if subtotal <= discount { return 0; }
    let due = subtotal - discount;
    return due + (due * 7 + 50) / 100;""",
    "steps": """    let n = x % 64;
    let stop = x / 64 % 64;
    var total: usize = 0;
    var i: usize = 0;
    while i < n {
        i = i + 1;
        if i % 3 == 0 { continue; }
        if i >= stop { break; }
        total = total + i;
    }
    return total;""",
    "branch": """    if x % 113 == 17 { return x % 31 + 9; }
    return x % 31 + 1;""",
}


def source(task, mode):
    body = TASKS[task]
    if mode in ("c", "cpp"):
        body = (
            body.replace("let ", "const size_t ")
            .replace("var ", "size_t ")
            .replace(": usize", "")
        )
        for cond in (
            "subtotal <= discount",
            "i < n",
            "i % 3 == 0",
            "i >= stop",
            "x % 113 == 17",
        ):
            body = body.replace(cond + " {", "(" + cond + ") {")
        prefix = "#include <stddef.h>\n" + ('extern "C" ' if mode == "cpp" else "")
        head = prefix + "size_t fn_work(size_t x)"
    elif mode == "rust":
        head = '#[no_mangle]\npub extern "C" fn fn_work(x: usize) -> usize'
        body = body.replace("var ", "let mut ")
    elif mode == "goose":
        head = "export fn apply(x: u64) -> u64"
        body = body.replace("usize", "u64")
    else:
        head = "fn work(x: usize) -> usize"
        body = body.replace(";", "")
    return (
        head + " {\n" + body + "\n}\n" + ("fn main() {}\n" if mode == "goose" else "")
    )


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    def generate(self):
        if self.mode == "llvm":
            return lower(self.text, library=True)
        if self.mode in ("gcc", "clang"):
            return optimize(self.text, compact=True, library=True)[0].build(True)
        return self.text


def model(task, x):
    if task == "invoice":
        value = (x & 65535) * ((x >> 16) & 511)
        return (107 * max(0, value - ((x >> 25) & 511)) + 50) // 100
    if task == "steps":
        last = min(x & 63, max(0, ((x >> 6) & 63) - 1))
        m = last // 3
        return (last * (last + 1) - 3 * m * (m + 1)) // 2
    assert task == "branch"
    return divmod(x, 31)[1] + (9 if divmod(x, 113)[1] == 17 else 1)


def edge_inputs():
    top = 2**64 - 1
    rng = Random(SEED)
    xs = list(range(4096)) + [top - i for i in range(256)]
    xs.extend(
        (d << 25) + (n << 16) + p
        for p in (0, 1, 7, 65535)
        for n in (0, 1, 2, 511)
        for d in (0, 1, 6, 7, 8, 510, 511)
    )
    return xs + [rng.getrandbits(64) for _ in range(8192)]


def case(task):
    def verify(exe, kernel):
        assert invoke(exe, [])[0] == []
        xs = edge_inputs()
        assert invoke(exe, xs)[0] == [model(task, x) for x in xs]

    rng = Random(SEED)
    # Include discount saturation, exact equality, early exits and both branch outcomes.
    cycle = [0, 1, 17, 7 + (1 << 16) + (7 << 25), 2**64 - 1, 130, 65536, 1 << 25]
    cycle.extend(rng.getrandbits(64) for _ in range(23))
    samples = {}
    repeats = (8192, 256, 32) if task == "steps" else (65536, 2048, 256)
    for n, reps in zip(SIZES, repeats, strict=True):
        seq = [cycle[i % len(cycle)] for i in range(n)]
        shuffle = seq.copy()
        rng.shuffle(shuffle)
        for label, inputs in zip(ORDERS, (seq, shuffle, sorted(seq)), strict=True):
            outputs = [model(task, x) for x in inputs]
            samples[f"{n}-{label}"] = (inputs, outputs, reps)
    return Case({m: Kernel(source(task, m), m) for m in MODES}, samples, PAIRS, verify)
