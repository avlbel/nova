"""Forward at smaller dynamic lengths, with a preinitialized suffix in every language."""

from functools import partial
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.bench import Kernel, PEERS, peer
from versus_c.records.extent import (
    Case,
    Study,
    HERE,
    DRIVER_BYTES as ORIGINAL,
    hand,
    setup,
    samples,
    verify,
    match,
    TAGS,
    measure,
    band,
)
from versus_c.records.forward import REFS, suite as previous
from versus_c.records.manual import rules
from versus_c.records.report import table

SIZES = {31: 32768, 257: 24576, 1024: 12288, 4093: 4096}
SEED = 201247
KEYS = tuple(f"{n}-{tag}" for n in SIZES for tag in TAGS)
# Nova initializes through a typed record lvalue in its translation unit.
# Foreign libraries without a prepare symbol need plain words instead.
DRIVER_BYTES = ORIGINAL.replace(
    b"extern void prepare(size_t,size_t *,size_t *);",
    b"extern void prepare(size_t,size_t *,size_t *) __attribute__((weak));",
).replace(
    b"    prepare(n,a,out);",
    b"""    if (prepare) prepare(n,a,out);
    else {
        size_t rows=n/3;
        for(size_t i=0;i<rows;i++) out[i]=a[2*rows+i];
    }""",
)


def foreign(changed, lang):
    first, second = rules("page", changed)
    if lang == "cpp":
        code = hand(changed, False).removesuffix(setup(False))
        return code.replace("void batch(", 'extern "C" void batch(').replace(
            "restrict", "__restrict"
        )
    code = peer("page", lang, changed)
    if lang == "rust":
        old = "for i in 0..n {"
        new = """let used = if n==0 {0} else {src[0] >> 16};
    assert!(used <= n);
    for i in 0..used {"""
        loop = "for i in used..n {"
        read = "let v = dst[i];"
        step = ""
    elif lang == "go":
        old = "for i:=0; i<n; i++ {"
        new = """used := 0
    if n > 0 { used = int(src[0] >> 16) }
    if used > n { panic("count") }
    for i:=0; i<used; i++ {"""
        loop = "for i:=used; i<n; i++ {"
        read = "v := dst[i];"
        step = ""
    else:
        assert lang == "goose"
        old = "while i < n {"
        new = """var used:i64 = 0;
    if n > 0 { used = (src[0] / 65536) as! i64; }
    if used > n { return -1; }
    while i < used {"""
        loop = "while i < n {"
        read = "let v = dst[i];"
        step = "i+=1;"
    assert code.count(old) == 1
    before, after = code.replace(old, new).split("\n    }", 1)
    return (
        before
        + f"""
    }}
    {loop}
        {read}
        dst[n+i] = {first};
        dst[2*n+i] = {second};
        {step}
    }}"""
        + after
    )


def suite():
    cases = {}
    for changed, (name, case) in enumerate(previous().cases.items()):
        apps = dict(case.kernels)
        for k in PEERS:
            apps[k] = Kernel(foreign(changed, k), k, "page")
        pairs = case.pairs + tuple(("c", k) for k in PEERS)
        data = samples(changed, SIZES, SEED, sizes=SIZES)
        cases[name] = Case(apps, data, pairs, partial(verify, changed))
    return Study(cases, SEED, 32, DRIVER_BYTES)


def report(study, root):
    table(study, root, ("forward",), sizes=KEYS, verbose="--details" in sys.argv)
    groups = study.replay(root)
    for n in SIZES:
        passed = gains = 0
        for tag in TAGS:
            key = f"{n}-{tag}"
            for case in study.cases:
                for tool in ("gcc", "clang"):
                    results = {
                        a: measure(groups, case, tool, key, a, "forward") for a in REFS
                    }
                    failed = [
                        a
                        for a, (q, _, mem) in results.items()
                        if max(q) > 1.10 or mem > 32768
                    ]
                    q, splits, _ = results["prefix"]
                    gain = max(q) <= 0.80 and max(splits) < 1
                    passed += not failed
                    gains += gain
                    print(
                        "strict",
                        case,
                        tool,
                        key,
                        ",".join(failed) or "OK",
                        "gain",
                        gain,
                        *(a + " " + band(results[a][0]) for a in REFS),
                    )
        print(
            "all",
            n,
            "passed",
            passed,
            "gains",
            gains,
            "of",
            len(TAGS) * len(study.cases) * 2,
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    # Build Go archives reproducibly across temporary source directories.
    os.environ["GOFLAGS"] = "-trimpath"
    root = HERE / "small"
    if "--verdict" in sys.argv:
        report(suite(), root)
    elif "--match" in sys.argv:
        match(suite(), root)
    else:
        suite().cli(root)
