"""Isolate vector width and number of accumulators in the same fused wrapper."""

import subprocess as sp
import sys
import tempfile
from pathlib import Path

from run import HERE, SOURCE, Compiler, build, measure, report


def experiment(width, lanes):
    """Just this workload (x >= 0, x + 7). The wrapper and tail stay unchanged."""
    vector = f"__m{width}i"
    mm = f"_mm{width}"
    terms = f"{mm}_cvtepu32_epi64(selected)"
    if width == 256:
        terms = """_mm256_add_epi64(
            _mm256_cvtepu32_epi64(_mm256_castsi256_si128(selected)),
            _mm256_cvtepu32_epi64(_mm256_extracti128_si256(selected,1)))"""
    return f"""
{vector} sums[{lanes}]={{0}};
for (;n-i>={lanes * 8};i+={lanes * 8}) {{
    #pragma GCC unroll {lanes}
    for (size_t j=0;j<{lanes};++j) {{
        __m256i x=_mm256_loadu_si256((const __m256i *)(data+i+8*j));
        __m256i selected=_mm256_andnot_si256(_mm256_srai_epi32(x,31),
            _mm256_add_epi32(x,_mm256_set1_epi32(7)));
        sums[j]={mm}_add_epi64(sums[j],{terms});
    }}
}}
for (size_t j=1;j<{lanes};++j) sums[0]={mm}_add_epi64(sums[0],sums[j]);
uint64_t partial[{width // 64}];
{mm}_storeu_si{width}(({vector} *)partial,sums[0]);
for (size_t j=0;j<{width // 64};++j) total+=partial[j];
"""


def variants(d):
    from fusion01 import blocks
    from loopir01 import Loop

    if "avx512f" not in Path("/proc/cpuinfo").read_text().split():
        raise RuntimeError("The additional controls require AVX-512F")
    all_apps = build(d)
    apps = {k: all_apps[k] for k in ("fused", "rust_mask", "goose_mask")}
    c = Compiler(SOURCE, opt_ranges=True, loop_ir="auto", fuse_loops=True)
    code = c.build(True)
    block = blocks(Loop("filter", "i32", ">=", 0), 7)
    assert code.count(block) == 1
    for width, lanes in ((256, 4), (512, 1), (512, 4)):
        name = f"v{width}x{lanes}"
        (d / "generated.h").write_text(code.replace(block, experiment(width, lanes)))
        apps[name] = d / name
        sp.run(
            [
                "cc",
                "-O3",
                "-march=native",
                "-I",
                d,
                "driver.c",
                "bridge.c",
                "-o",
                apps[name],
            ],
            cwd=HERE,
            check=True,
        )
    return apps


if __name__ == "__main__":
    path = HERE / "partials.csv"
    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            measure(variants(Path(tmp)), path, 21)
    report(path)
