"""An existing EAN-13 calculation with a new per-element output adapter."""

from functools import lru_cache
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trials.repair.native import invoke
from versus_c.effects.run import oracle
from versus_c.residue.kernels import HERE, Kernel
from versus_c.residue.series import Case, Study

SOURCE = HERE.parent / "effects"
MODES = ("base", "choose", "offset", "shift")

NOVA_LOOP = """
fn classes(xs: &Array<usize>, dst: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < xs.len {
        let product = describe(xs[i])
        dst[i] = product.prefix * 10 + product.digit
        i = i + 1
    }
    return i
}
"""
C_LOOP = """
#ifdef __cplusplus
extern "C"
#endif
void batch(size_t n, size_t *xs, size_t *dst) {
    for (size_t i=0; i<n; i++) {
        Product p=describe(xs[i]);
        dst[i]=10*p.prefix + p.digit;
    }
}
"""
RUST_LOOP = """
#[no_mangle]
pub unsafe extern "C" fn batch(n: usize, a: *const u64, dst: *mut u64) {
    let xs = std::slice::from_raw_parts(a,n);
    let ys = std::slice::from_raw_parts_mut(dst,n);
    for (out,&x) in ys.iter_mut().zip(xs) {
        let p=describe(x);
        *out=10*p.prefix+p.digit;
    }
}
"""
GOOSE_LOOP = """
export fn apply(xs: const u64[:], dst: u64[:]) -> i64 {
    var i: i64 = 0;
    while i < xs.len {
        let p = describe(xs[i]);
        dst[i] = 10 * p.prefix + p.digit;
        i += 1;
    }
    return i;
}
"""
GO = """
package main
import "C"
import "unsafe"

func fields(x C.size_t) (C.size_t,C.size_t) {
    rest,sum := x,C.size_t(0)
    for i:=0; i<6; i++ {
        sum += rest%10*3
        rest /= 10
        sum += rest%10
        rest /= 10
    }
    return x/1000000000%1000,(10-sum%10)%10
}

//export batch
func batch(n C.size_t, a,dst *C.size_t) {
    xs:=unsafe.Slice(a,n)
    ys:=unsafe.Slice(dst,n)
    for i,x:=range xs {
        prefix,digit:=fields(x)
        ys[i]=10*prefix+digit
    }
}
func main() {}
"""


def kernels():
    def append(ext, wrapper):
        return (SOURCE / ("work." + ext)).read_text() + wrapper

    text = append("nova", NOVA_LOOP)
    result = {mode: Kernel(text, mode, 1) for mode in MODES}
    for mode in ("c", "cpp"):
        result[mode] = Kernel(append("c", C_LOOP), mode)
    result["rust"] = Kernel(append("rs", RUST_LOOP), "rust")
    result["goose"] = Kernel(append("goose", GOOSE_LOOP), "goose")
    result["go"] = Kernel(GO, "go")
    return result


@lru_cache(maxsize=32768)
def expected(x):
    prefix, digit = oracle(x)
    assert 0 <= digit <= 9 and 0 <= prefix <= 999
    return prefix * 10 + digit


def verify(exe, kernel, *, xs):
    for sample in ([], [0], [1], [999999999999], [400638133393], xs[:31]):
        assert invoke(exe, sample)[0] == list(map(expected, sample))


def experiment():
    from functools import partial

    assert expected(400638133393) == 4001
    rng = Random(191234)
    xs = [0, 1, 999999999999, 400638133393]
    xs.extend(rng.randrange(10**12) for _ in range(32768 - len(xs)))
    grouped = sorted(xs, key=lambda x: expected(x) % 10)
    data = {
        name: (values, list(map(expected, values)), 128)
        for name, values in (("random", xs), ("grouped", grouped))
    }
    apps = kernels()
    pairs = tuple(("base", m) for m in MODES[1:]) + tuple(("c", m) for m in apps)
    return Study({"ean": Case(apps, data, pairs, partial(verify, xs=xs))}, 191235, 32)


if __name__ == "__main__":
    experiment().cli(HERE / "ean")
