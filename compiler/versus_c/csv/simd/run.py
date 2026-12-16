"""CSV scan experiment. Run in compiler/versus_c/csv with python3 simd/run.py."""

import csv
import hashlib
import random
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from statistics import median, quantiles

HERE = Path(__file__).resolve().parent
CSV = HERE.parent
sys.path.insert(0, str(CSV))
import bench
from study.run import documents as earlier

ROUNDS = 25
REPS = 10
MODES = (
    "nova",
    "raw",
    "cache",
    "auto",
    "adaptive",
    "separators",
    "goose",
    "skip",
    "c",
    "c_auto",
    "cpp",
    "rust",
)


def documents():
    yield from earlier()
    rng = random.Random(962831)
    # New distributions kept separate from the initial tuning set.
    yield (
        "tiny",
        bench.encode([str(rng.randrange(10)) for _ in range(16)] for _ in range(8192)),
    )
    yield (
        "medium",
        bench.encode(
            [
                str(i),
                'note "' + "я" * rng.randrange(3, 30) + '"',
                "a," * rng.randrange(4, 28),
                "x" * rng.randrange(9, 65),
            ]
            for i in range(4096)
        ),
    )
    yield (
        "wide",
        bench.encode(
            [str(i), "x" * rng.randrange(256, 1025), "東京" * rng.randrange(32, 101)]
            for i in range(900)
        ),
    )

    yield (
        "pairs",
        bench.encode(
            [str(rng.randrange(10, 100)) for _ in range(12)] for _ in range(6144)
        ),
    )
    blocks = [["a"] * 8, ["z" * 46] * 8]
    yield "alternating", bench.encode(blocks[(j // 128) % 2] for j in range(4096))


def generate():
    comp = bench.Compiler(bench.SOURCE.read_text(), opt_ranges=True, opt_scans=True)
    code = comp.build(True)
    assert [s["stops"] for s in comp.info["csv_into"]["byte_scans"]] == [
        [34],
        [44, 10, 13, 34],
    ]
    return code


def adaptive(quotes=True):
    # Standalone experiment in dispatch. Both loop bodies come directly from
    # Compiler. Share its original slow path and stack infrastructure.
    c = bench.Compiler(bench.SOURCE.read_text(), opt_ranges=True)
    c.build(True)
    sig = "bool fn_csv_into("
    scalar = c.done["csv_into"].split(sig)[1]
    code = generate()
    assert code.count(sig) == 1
    combined = code.replace(
        sig, "static bool scalar_csv_into(" + scalar + "static bool vector_csv_into("
    ).replace(
        "bool fn_parse_csv(",
        """
static inline unsigned density(const uint8_t *p) {
    __m256i x = _mm256_loadu_si256((const __m256i *)p);
    __m256i m = _mm256_cmpeq_epi8(x, _mm256_set1_epi8(44)) |
                _mm256_cmpeq_epi8(x, _mm256_set1_epi8(10)) |
                _mm256_cmpeq_epi8(x, _mm256_set1_epi8(13)) |
                _mm256_cmpeq_epi8(x, _mm256_set1_epi8(34));
    return __builtin_popcount((unsigned)_mm256_movemask_epi8(m));
}

bool fn_csv_into(NString s, Array_0_String *fields, Array_0_usize *ends) {
    if (s.len < 96 ||
        density(s.data) + density(s.data+(s.len-32)/2) + density(s.data+s.len-32) >= 32)
        return scalar_csv_into(s, fields, ends);
    return vector_csv_into(s, fields, ends);
}
bool fn_parse_csv(""",
        1,
    )

    if not quotes:
        combined = combined.replace(
            " |\n                _mm256_cmpeq_epi8(x, _mm256_set1_epi8(34));",
            ";",
        )
        assert "_mm256_set1_epi8(34)" not in combined
    return combined


def c_control():
    # Keep C's allocator and output API. Mirror the Nova/Goose skip rule.
    source = (CSV / "scan.c").read_text()
    start = source.index("                        size_t start = i;")
    end = source.index("                        ++i;", start)
    source = (
        source[:start]
        + """                        if (i == n) return 0;
                        if (s[i] != 34) {
                            size_t start = i++;
                            i = scan_one(text, i, 34);
                            if (i == n) return 0;
                            append(out, s+start, i-start);
                        }
"""
        + source[end:]
    )
    start = source.index("                    while (i < n && s[i] != ','")
    end = source.index("                    append(out,", start)
    source = (
        source[:start]
        + """                    i = scan_four(text, i, &hits, 44, 10, 13, 34);
                    if (i < n && s[i] == 34) return 0;
"""
        + source[end:]
    )
    source = source.replace(
        "    size_t i = 0;",
        """    NMatches hits = {0};
    NString text = {s,n};
    size_t i = 0;""",
    )
    return (
        '#include "api.h"\ntypedef struct { const uint8_t *data; size_t len; } NString;\n#include "scan01.h"\n'
        + source
    )


def build(d):
    apps = bench.build(d)
    cc = ["cc", "-O3", "-march=native", "-I", d, "driver.c"]

    def compile_app(key, *args):
        apps[key] = d / key
        sp.run([*cc, *args, "-o", apps[key]], check=True, cwd=CSV)

    sp.run(
        [
            "goose",
            "--standalone",
            "--header",
            d / "go.h",
            "-o",
            d / "skip.c",
            CSV / "study/skip.goose",
        ],
        check=True,
    )
    compile_app("skip", "-DGOOSE", d / "skip.c", "-lm", "-ldl", "-pthread")
    (d / "generated.h").write_text(generate())
    compile_app("raw", "-DNOVA_SCAN_NO_PREFIX", "-DNOVA_SCAN_RELOAD", "bridge.c")
    compile_app("cache", "-DNOVA_SCAN_NO_PREFIX", "bridge.c")
    compile_app("auto", "bridge.c")
    (d / "generated.h").write_text(adaptive())
    compile_app("adaptive", "bridge.c")
    (d / "generated.h").write_text(adaptive(quotes=False))
    compile_app("separators", "bridge.c")
    (d / "control.c").write_text(c_control())
    compile_app("c_auto", "-I", CSV, "-I", CSV.parents[1], d / "control.c")
    return apps


def run(d):
    apps = build(d)
    bench.verify(apps)
    rng = random.Random(75631)
    with (d / "results.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["kind", "round", "mode", "reps", "total_ns", "peak_kib"])
        for kind, doc in documents():
            data = bench.fixture(doc)
            expected = bench.oracle(doc)
            for m, app in apps.items():
                if sp.check_output([app, "0"], input=data, timeout=10) != expected:
                    raise ValueError((kind, m))
            for r in range(ROUNDS):
                for m in rng.sample(MODES, len(MODES)):
                    ns, peak = map(
                        int,
                        sp.check_output(
                            [apps[m], str(REPS)], input=data, timeout=15
                        ).split(),
                    )
                    out.writerow([kind, r, m, REPS, ns, peak])
            f.flush()
            print(kind, "done", flush=True)
    (HERE / "results.csv").write_bytes((d / "results.csv").read_bytes())


def report():
    rows = list(csv.DictReader((HERE / "results.csv").read_text().splitlines()))
    docs = dict(documents())
    assert len(rows) == len(docs) * ROUNDS * len(MODES)
    for kind, doc in docs.items():
        print(kind, len(doc.encode()), hashlib.sha256(doc.encode()).hexdigest())
        t = {}
        for m in MODES:
            group = [r for r in rows if r["kind"] == kind and r["mode"] == m]
            assert [int(r["round"]) for r in group] == list(range(ROUNDS))
            t[m] = [int(r["total_ns"]) / int(r["reps"]) / 1000 for r in group]
            print(m, round(median(t[m]), 2), median(int(r["peak_kib"]) for r in group))
        for ref in ("nova", "skip", "goose", "c_auto", "auto", "adaptive"):
            ratios = [a / b for a, b in zip(t["separators"], t[ref])]
            print(
                ref,
                "paired %",
                *[round((x - 1) * 100, 2) for x in quantiles(ratios, n=4)],
                "wins",
                sum(x < 1 for x in ratios),
            )


if __name__ == "__main__":
    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp))
    report()
