"""Scalar reference kernels for the bundle ABI. Configure once in the new runner."""
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).resolve().parents[1] / "bundle"))
import foreign


# Keep both carried values in scalar locals. The only array read is the next word.
C = """    if (!len) return 0;
    const size_t modulus = limit % 65519 + 2;
    size_t state = 0, prev = xs[0] % modulus;
    dst[0] = prev;
    for (size_t i = 1; i < len; ++i) {
        const size_t old = state, x = xs[i] % modulus;
        state = (old + x + prev) % modulus;
        prev = PRED;
        dst[i] = prev;
    }"""

RUST = """    if let Some((head, tail)) = dst.split_first_mut() {
        let modulus = limit % 65519 + 2;
        let mut state = 0;
        let mut prev = xs[0] % modulus;
        *head = prev;
        for (&word, out) in xs.iter().skip(1).zip(tail) {
            let old = state;
            let x = word % modulus;
            state = (old + x + prev) % modulus;
            prev = PRED;
            *out = prev;
        }
    }"""

ZIG = """    if (len == 0) return 0;
    const modulus = limit % 65519 + 2;
    var state: usize = 0;
    var prev = xs[0] % modulus;
    dst[0] = prev;
    for (xs[1..], dst[1..]) |word, *out| {
        const old = state;
        const x = word % modulus;
        state = (old + x + prev) % modulus;
        prev = PRED;
        out.* = prev;
    }"""

GOOSE = """    if len == 0 { return 0; }
    let modulus = limit % 65519 + 2;
    var state: u64 = 0;
    var prev = xs[0] % modulus;
    dst[0] = prev;
    var i: i64 = 1;
    while i < len {
        let old = state;
        let x = xs[i] % modulus;
        state = (old + x + prev) % modulus;
        prev = PRED;
        dst[i] = prev;
        i += 1;
    }"""

BLOOD = """    if len == 0 { return 0 }
    let modulus = limit % 65519 + 2
    let state = 0u64
    let prev = xs[0] % modulus
    dst[0] = prev
    let i = 1u64
    while i < len {
        let old = state
        let x = xs[i] % modulus
        state = (old + x + prev) % modulus
        prev = PRED
        dst[i] = prev
        i += 1
    }"""


def configure():
    """Reuse the previous compiler flags, headers, adapters and eight exports."""
    foreign.PREDICATES = {
        "E": tuple(f"(old + state * {k}) % modulus" for k in range(2, 10)),
        "R": tuple(f"(old * {k} + x + state) % modulus" for k in range(2, 10)),
    }
    foreign.C_BODY = dict.fromkeys("ER", C)
    foreign.RUST_BODY = dict.fromkeys("ER", RUST)
    foreign.ZIG_BODY = dict.fromkeys("ER", ZIG)
    foreign.GOOSE_BODY = dict.fromkeys("ER", GOOSE)
    foreign.BLOOD_BODY = dict.fromkeys("ER", BLOOD)
