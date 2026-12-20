"""A data-dependent number of updated rows with existing full-width records."""

from functools import partial
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick.programs import DRIVER
from trials.repair.native import invoke
from versus_c.calls.measure import read
from versus_c.records.bench import (
    Case,
    Study,
    HERE,
    SIZES,
    Kernel,
    bridge,
    manual,
    source,
    pack,
    orders,
    probes,
)
from versus_c.records.domain import TOP, record, views
from versus_c.records.manual import rules
from versus_c.records.controls import measure, band, verdict
from versus_c.records.prefix import MODES

LENGTHS = (1024, 8191)
TAGS = ("zero", "half", "last", "full")
SAMPLES = tuple(f"{n}-{tag}" for n in LENGTHS for tag in TAGS)
COUNT = """
    size_t count = n ? a[0] >> 16 : 0;
    if(count > n) abort();"""
DRIVER_BYTES = DRIVER.read_bytes().replace(
    b"    batch(n,a,out);\n    uint64_t begin",
    b"    extern void prepare(size_t,size_t *,size_t *);\n"
    b"    prepare(n,a,out);\n    batch(n,a,out);\n    uint64_t begin",
)
assert DRIVER_BYTES.count(b"prepare(n,a,out);") == 1


def setup(nova):
    assign = "((S_Record *)out)[i]=(S_Record){.f_address=a[2*n+i]}" if nova else "out[i]=a[2*n+i]"
    return f"""
void prepare(size_t len,size_t *a,size_t *out) {{
    size_t n=len/3;
    for(size_t i=0;i<n;++i) {assign};
}}
"""


def hand(changed, wide):
    first, second = rules("page", changed)
    code = manual("page", changed).replace("i<n;", "i<count;")
    if wide:
        code = code.replace("uint32_t", "size_t")
    assert code.count("i<count;") == 1 and code.endswith("}\n")
    code = code.replace("size_t n=len/3;", "size_t n=len/3;" + COUNT)
    return (
        "#include <stdlib.h>\n"
        + code[:-2]
        + f"""
    for(size_t i=count;i<n;++i){{
        size_t v=out[i];
        out[n+i]={first};
        out[2*n+i]={second};
    }}
}}
"""
        + setup(False)
    )


class Dynamic(Kernel):
    def generate(self):
        descriptor = bridge("page").replace("size_t n=len/3;", "size_t n=len/3;" + COUNT)
        assert descriptor.count(".data=a,.len=n") == 1
        descriptor = descriptor.replace(".data=a,.len=n", ".data=a,.len=count")
        return self.cls(self.text).build(True) + descriptor + setup(True)


def batch(rows, count, changed):
    n = len(rows)
    assert 0 <= count <= n <= TOP >> 16
    data = pack(rows)
    if n:
        data[0] = (data[0] & 65535) | (count << 16)
    values = [record("page", row)[0] if i < count else row[2] for i, row in enumerate(rows)]
    return data, values + pack([views("page", (v,), changed) for v in values])


def verify(changed, exe, kernel):
    for rows in probes("page"):
        n = len(rows)
        for k in sorted({0, n // 2, n, max(0, n - 1), min(n, 1)}):
            data, expected = batch(rows, k, changed)
            assert invoke(exe, data)[0] == expected, (kernel.mode, n, k)


def samples(changed, lengths=LENGTHS, seed=201239, *, sizes=SIZES):
    result = {}
    for n in lengths:
        for order, rows in orders("page", n, seed + changed).items():
            for tag, count in zip(TAGS, (0, n // 2, n - 1, n), strict=True):
                result[f"{n}-{tag}-{order}"] = (*batch(rows, count, changed), sizes[n])
    return result


def suite():
    cases = {}
    for changed in (False, True):
        apps = {k: Kernel(hand(changed, k == "wide"), k, "page") for k in ("c", "wide")}
        for name, cls in MODES.items():
            apps[name] = Dynamic(source("page", changed), name, "page", cls)
        pairs = (
            ("c", "c"),
            ("c", "prefix"),
            ("wide", "prefix"),
            ("base", "prefix"),
            ("carry", "prefix"),
        )
        key = "page_edit" if changed else "page"
        cases[key] = Case(apps, samples(changed), pairs, partial(verify, changed))
    return Study(cases, 201239, 32, DRIVER_BYTES)


def compare(study, root):
    verdict(
        study, root, ("prefix",), sizes=SAMPLES, verbose="--details" in sys.argv, previous="carry"
    )
    groups = study.replay(root)
    for n in SAMPLES:
        passes = []
        for case in study.cases:
            for tool in ("gcc", "clang"):

                def check(a):
                    return measure(groups, case, tool, n, a, "prefix")

                good = all(
                    max(q) <= 1.1 and mem <= 32768
                    for q, _, mem in map(check, ("c", "wide", "base", "carry"))
                )
                passes.append(good)
                gain, sub, _ = check("carry")
                print(
                    "change",
                    case,
                    tool,
                    n,
                    good,
                    band(gain),
                    band(sub),
                    "regression",
                    max(gain) > 1.1,
                    "gain",
                    max(gain) < 0.8 and max(sub) < 1,
                )
        print("all", n, sum(passes), all(passes))


def match(study, root):
    study.replay(root)
    with tempfile.TemporaryDirectory() as work:
        _, builds = study.prepare(Path(work))
        for row, new in zip(read(root / "builds.csv"), builds, strict=True):
            assert all(
                row[field] == new[field]
                for field in ("case", "tool", "mode", "payload", "binary", "assembly")
            ), row
    print("identical", len(builds))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "extent"
    if "--verdict" in sys.argv:
        compare(suite(), root)
    elif "--match" in sys.argv:
        match(suite(), root)
    else:
        suite().cli(root)
