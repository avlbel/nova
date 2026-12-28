"""One real consumer in the source module. All variants start from checked nodes."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "prefix"))
from check import KNOWN, fixture, reference
from avx import answer, FORMULAS
from loops import Variant, oracle
from proof import Maps, Quotient, Local, Output, prefix, lower
from ir01 import optimize
from syntax01 import Error

TASKS = ("level", "hours", "invoice", "rgb", "branch")
NOVA = ("base", "map", "width", "shape", "early", "shared")

RUN = """
fn run(src:&mut Array<usize>, dst:&mut Array<usize>, reps:usize)->usize {
    var p: usize = 0
    var t: usize = 0
    var sum: usize = 0
    while t < reps {
        let k = work(&src, &mut dst)
        if k > 0 {
            let v = dst[p]
            sum = sum + v + k
            src[p] = v * 65537 + t
            p = p + 1
            if p == k { p = 0 }
        }
        t = t + 1
    }
    return sum
}
"""

C_RUN = """
static size_t work(const size_t *restrict a, size_t *restrict dst, size_t n) {
    for (size_t i = 0; i < n; ++i) dst[i] = charge(a[i]);
    return n;
}

size_t fn_run_plain(size_t *restrict src, size_t *restrict dst, size_t n, size_t reps) {
    size_t sum = 0, p = 0;
    for (size_t t = 0; t < reps; ++t) {
        const size_t k = work(src, dst, n);
        if (k > 0) {
            const size_t v = dst[p];
            sum += v + k;
            src[p] = v * 65537 + t;
            if (++p == k) p = 0;
        }
    }
    return sum;
}
"""


def text(task):
    return (KNOWN[task].text if task in KNOWN else fixture(task)) + RUN


def manual(task, mode):
    assert mode in ("c", "small") and (mode == "c" or task in KNOWN)
    kind = type(KNOWN[task]) if task in KNOWN else Variant
    head, marker, _ = kind(task, mode).text.partition("void fn_work(")
    assert marker and "static size_t charge(" in head
    return head + C_RUN


class Width(Maps):
    """Diagnostic. Keep the original loop even when both changes would apply."""
    def checked_function(self, k, params, ret, body):
        self.local_class = Quotient if k in self.divisions else Local
        return Output.checked_function(self, k, params, ret, body)


class Shape(Maps):
    """Diagnostic. Keep original arithmetic on the four recognized workloads."""
    def checked_function(self, k, params, ret, body):
        f = Output.checked_function(self, k, params, ret, body)
        info = self.decisions[k]
        if "helper" in info:
            f.lines[:] = [prefix(info["source"], info["destination"], info["helper"], info["check"])]
        return f


def emit(source, mode):
    if mode == "base":
        return reference(source)
    if mode == "map":
        return lower(source)[0]
    if mode in ("early", "shared"):
        from short_output import Early, Shared
        output, _ = optimize(source, compact=True, library=True,
                             _output=Early if mode == "early" else Shared)
        return output.build(True)

    backend = {"shape": Shape, "width": Width}[mode]
    output, _ = optimize(source, compact=True, library=True, _output=backend)
    return output.build(True)


def transfer(task, x):
    return answer(task, x) if task in FORMULAS else oracle(task, x)


def model(task, inputs, initial, reps, *, slow=False):
    """After one whole pass only src[p] can have changed since that pass."""
    src, dst = inputs.copy(), initial.copy()
    n = len(src)
    assert n <= len(dst)
    p = checksum = 0
    if n:
        for t in range(reps):
            if slow or not t:
                dst[:n] = [transfer(task, x) for x in src]
            else:
                dst[prev] = transfer(task, src[prev])
            checksum += dst[p] + n
            src[p] = dst[p] * 65537 + t
            prev, p = p, (p+1) % n
    assert checksum < 2**64 and max(src, default=0) < 2**64
    return checksum, src, dst


def check():
    for task in TASKS:
        source = text(task)
        c, report = lower(source)
        assert not report["run"]["applied"]
        assert report["work"]["applied"] == (task in KNOWN)
        ordinary = reference(source)
        if task in KNOWN:
            assert len(report["work"]["divisions"]) == 1
            assert len({ordinary, c, emit(source, "shape"), emit(source, "width")}) == 4
        else:
            assert c == ordinary
        print(task, report["work"])
        for n in (0, 1, 2, 31, 32, 33):
            xs = [2**64-1-i for i in range(n)]
            for reps in (0, 1, 2, n, 2*n+3):
                args = task, xs, [777]*(n+3), reps
                assert model(*args) == model(*args, slow=True)
    a = text("hours")
    for source, code in ((a.replace("work(&src", "other(&src"), "E_UNKNOWN"),
                         (a.replace("work(&src, &mut dst)", "work(&src, &dst)"), "E_TYPE")):
        diagnostics = []
        for mode in ("base", "map"):
            try:
                emit(source, mode)
            except Error as e:
                assert e.code == code, str(e)
                diagnostics.append((e.pos, e.message))
            else:
                raise AssertionError(f"expected {code}")
        assert diagnostics[0] == diagnostics[1]
    for bad in (a.replace("i + 1", "i + 2"), a.replace("a[i]", "a[0]"),
                a + "fn extra(x:usize)->usize { return charge(x) }\n"):
        assert not lower(bad)[1]["work"]["applied"]
        assert lower(bad)[0] == reference(bad)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    check()
