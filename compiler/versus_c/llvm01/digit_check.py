"""Test raw digit observations, stack state, refusal and exact traps under D127."""

import argparse
from collections import Counter
import os
from pathlib import Path
import signal
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory

from wide_sum import VARIANTS, emit
from digit_cases import DIRECT, LABELS, cases, evaluate, program, samples
from select_check import SAN, baseline, command

HOST = r"""
#include <assert.h>
#include <string.h>
int main(void) {
    uint32_t n;
    while (fread(&n,4,1,stdin)==1) {
        S_Item *p=n ? malloc(n*sizeof(*p)) : NULL;
        S_Item *copy=n ? malloc(n*sizeof(*p)) : NULL;
        assert(!n || (p && copy));
        if (n) {
            assert(fread(p,sizeof(*p),n,stdin)==n);
            memcpy(copy,p,n*sizeof(*p));
        }
        NStack st={p,n,1,n};
        Array_0_Item a={{&st,0,1},n,p};
        S_Stats result=fn_work(&a);
        assert(a.len==n && a.data==p && a.frame.stack==&st);
        assert(a.frame.mark==0 && a.frame.level==1);
        assert(st.top==n && st.depth==1 && st.capacity==n && st.data==p);
        assert(!n || !memcmp(p,copy,n*sizeof(*p)));
        printf("%zu",result.f_count);
        DIGITS
        putchar(10);
        free(copy);
        free(p);
    }
    return ferror(stdin);
}
"""


def driver(k):
    return HOST.replace(
        "DIGITS",
        "\n".join(
            f'printf(" %d %d",result.f_{label}_high,result.f_{label}_low);'
            for label in LABELS[:k]
        ),
    )


def mutations():
    for old, new in (
        ("&Array", "&mut Array"),
        ("i + 1 <", "i + 2 <"),
        ("i + 1].id", "i + 2].id"),
        ("count: usize = 0", "count: usize = 1"),
        ("count = count + 1", "count = count + 2"),
        ("th: i32 = 0", "th: i32 = 1"),
        ("th + row.id /", "th + row.stock /"),
        ("th + tl /", "th + vl /"),
        ("th + tl /", "th + tl %"),
        ("tl = tl %", "tl = vl %"),
        ("tl = tl %", "th = tl %"),
        ("vl + row.stock %", "vl + row.id %"),
        ("th + row.id /", "th - row.id /"),
        ("row.id >", "row.id + 1 >"),
        ("row.id >", "row.id >="),
        ("i = i + 1", "i = i + 2"),
        ("time_high: th", "time_high: tl"),
        ("time_high: th", "time_high: th + 1"),
        ("th = th + row", "th = th + 1\n            th = th + row"),
        ("        }\n        i =", "        } else { count = count + 1 }\n        i ="),
    ):
        assert old in DIRECT
        yield DIRECT.replace(old, new)
    yield DIRECT.replace("1048576", "8", 1)
    for r in (0, 1, 3, 1023, 1073741825):
        yield DIRECT.replace("1048576", str(r))


def audit(variants=VARIANTS, compiler=emit):
    assert program() == DIRECT
    refused = 0
    for text in mutations():
        original = baseline(text)
        for variant in variants:
            code, trace = compiler(text, variant)
            assert trace["work"]["digits"]["reason"] and original == code, text
            refused += 1
    renamed = (
        DIRECT.replace("work", "reduce")
        .replace("th", "upper")
        .replace("stock", "delta")
    )
    for variant in variants:
        code, trace = compiler(renamed, variant)
        assert trace["reduce"]["digits"]["variant"] == variant and "nv_pairs" in code
    print("refused", refused, flush=True)


def encode(rows):
    return pack("<I", len(rows)) + b"".join(pack("<ii", *item) for item in rows)


def test(root, sanitize, variants=VARIANTS, compiler=emit, source=samples):
    totals = Counter()
    for radii, cond, cols in cases():
        text = program(radii, cond, cols)
        ok = bytearray()
        replies = bytearray()
        traps = {}
        counts = Counter()
        for rows in source(min(radii)):
            result = evaluate(rows, radii, cond, cols)
            if isinstance(result, str):
                assert len(rows) > min(radii)
                traps.setdefault(result, encode(rows))
                continue
            ok.extend(encode(rows))
            replies.extend((" ".join(map(str, result)) + "\n").encode())
            counts["fast" if len(rows) <= min(radii) else "fallback"] += 1
        for variant in ("base", *variants):
            if variant == "base":
                code = baseline(text)
            else:
                code, trace = compiler(text, variant)
                assert trace["work"]["digits"]["radices"] == list(radii)
            (root / "test.c").write_text(code + driver(len(radii)))
            for cc in ("gcc", "clang"):
                args = []
                if sanitize:
                    args = [*SAN, "-no-pie"]
                    if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                        args += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
                command(root, cc, "-std=c11", "-O2", *args, "test.c", "-o", "run")

                def run(data):
                    return sp.run(
                        [root / "run"], input=data, capture_output=True, timeout=20
                    )

                p = run(ok)
                assert not p.returncode and not p.stderr and p.stdout == replies, (
                    variant,
                    radii,
                    cc,
                    p.stderr[:300],
                    p.stdout[:200],
                    replies[:200],
                )
                totals.update(
                    counts if variant != "base" else {"base": sum(counts.values())}
                )
                for pos, data in traps.items():
                    p = run(data)
                    assert (p.returncode, p.stdout, p.stderr) == (
                        -signal.SIGABRT,
                        b"",
                        f"{pos}: Nova trap: overflow\n".encode(),
                    ), (radii, pos, cc, variant, p)
                    totals["trap"] += 1
        print(radii, cond, dict(counts), list(traps), flush=True)
    assert totals["trap"] > 0
    print(dict(totals))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    audit()
    with TemporaryDirectory() as work:
        test(Path(work), args.sanitize)
