"""Directed D130 inputs with known stopping positions, independent forward answers."""
from argparse import ArgumentParser
from collections import Counter
import os
from pathlib import Path
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

import open_scan
import ir01
import verify_gate
import digit_cases as dc

SPECS = ((">", (2048,)), ("<", (4096, 8192)), ("!=", (8192, 4096, 16384)),
         ("==", (2**30, 2**29, 2**28)))
FIELDS = ("id", "stock", "cost", "gain")
WIDTH = 1024


def source(op, radices):
    with patch.object(dc, "FIELDS", FIELDS):
        src = dc.program(radices, (0, op, 0), range(1, len(radices)+1))
    return src.replace("stock: i32", "stock: i32\n    cost: i32\n    gain: i32")


def designs(k, groups):
    """For each group give the desired transition and its depth from the prefix end."""
    for last in sorted({1, (k+1)//2, k}):
        stagger = (last, max(1, last//2), 1)[:groups]
        for j in range(groups):
            depths = stagger[j:] + stagger[:j]
            yield [("equal", d) for d in depths]
            if last <= k-3:
                yield [("cross", d) for d in depths]
            if groups > 1:
                yield [("equal", last) if i == j else ("close", 0) for i in range(groups)]
    for kind in ("cancel", "bound", "close"):
        yield [(kind, 0)] * groups


def column(k, r, sign, kind, depth):
    """Specified nonzero residues, with all other selected values multiples of r."""
    tail = k + WIDTH - 1
    if kind == "close":
        return {tail: dc.HIGH if sign > 0 else 1-r}
    if kind == "bound":
        return {tail: sign}
    if kind == "cancel":
        return {0: -sign, tail: sign}
    p = k - depth
    assert 0 <= p < k
    if kind == "equal":
        return {p: sign, tail: sign}
    assert kind == "cross" and p >= 3
    # In forward order the first two cancel modulo r. Backward subtraction
    # at p overshoots, and consuming all earlier terms would flip the sign.
    return {p-3: sign*(1-r), p-2: -sign, p-1: -2*sign, p: 3*sign, tail: sign}


def rows(op, radices, k, profile, polarity, sparse):
    n = k + WIDTH
    assert n < min(radices)
    columns = [column(k, r, polarity*(-1)**j, kind, d)
               for j, (r, (kind, d)) in enumerate(zip(radices, profile, strict=True))]
    keep = set().union(*columns)
    key = 0
    for i in range(n):
        take = i in keep or not sparse or i % 127 == 0
        # A skipped extreme must affect neither the sign search nor the totals.
        values = [dc.HIGH, dc.LOW, dc.HIGH]
        if take:
            for j, (r, col) in enumerate(zip(radices, columns, strict=True)):
                values[j] = col.get(i, dc.LOW if (i+j) % 3 else 2**31-r)
        yield key, *values
        if take != (op == "=="):
            key += -1 if op == ">" else 1
    yield key, dc.HIGH, dc.LOW, dc.HIGH


def examples(op, radices):
    yield [], 0
    yield [(dc.LOW, dc.HIGH, dc.LOW, dc.HIGH)], 0
    for k in (1, 2, 3, 7, 17, 31, 32, 33, 65, 257, 511, 1023, 1024, 1025, 2048, 3071):
        if k + WIDTH >= min(radices):
            continue
        for profile in dict.fromkeys(map(tuple, designs(k, len(radices)))):
            for polarity in (1, -1):
                for sparse in (False, True):
                    data = list(rows(op, radices, k, profile, polarity, sparse))
                    yield data, max(d for _, d in profile)


def cases(op, radices):
    encoded = bytearray()
    outputs = []
    kinds = Counter()
    for data, depth in examples(op, radices):
        expected = dc.evaluate(data, radices, (0, op, 0), range(1, len(radices)+1))
        assert isinstance(expected, tuple)
        encoded.extend(pack("<I", len(data)))
        for row in data:
            encoded.extend(pack("<iiii", *row))
        outputs.append((depth, *expected))
        kinds["none" if not depth else "full" if depth == len(data)-1-WIDTH else "early"] += 1
    return encoded, outputs, kinds


def versions(op, radices):
    src = source(op, radices)
    normal = {}
    for mode in ("window", "defer"):
        with open_scan.compiler(mode):
            comp, _ = ir01.optimize(src, library=True, compact=True, digits=True)
            normal[mode] = comp.build(library=True)
            trace = comp.trace["work"]["digits"]
            assert trace["radices"] == list(radices) and trace["window_pairs"] == WIDTH
    layout = " && ".join(f"offsetof(S_Item, f_{field})=={4*i}" for i, field in enumerate(FIELDS))
    host = ("\n#include <stddef.h>\n"
            f'_Static_assert(sizeof(S_Item)==16 && {layout}, "item layout");\n'
            + verify_gate.driver(len(radices)))
    # GCC can lower the old single memcmp without any UBSan sites in main.
    # Check every field in C, including the fields used only by the caller.
    original = "assert(!n || !memcmp(p,copy,n*sizeof(*p)));"
    assert host.count(original) == 1
    same = " && ".join(f"p[i].f_{x}==copy[i].f_{x}" for x in FIELDS)
    host = host.replace(original, f"for(size_t i=0;i<n;++i) assert({same});")
    for mode, code in normal.items():
        yield mode, code + host
    code = normal["defer"]
    back = "const size_t nv_i=--nv_back;"
    assert code.count(back) == 1
    measured = "#include <stddef.h>\nstatic size_t observed;\n" + code.replace(back, back+" ++observed;")
    observer = host.replace("S_Stats result=", "observed=0; S_Stats result=")
    observer = observer.replace('printf("%zu",result.f_count);', 'printf("%zu %zu",observed,result.f_count);')
    yield "depth", measured + observer
    for j in range(len(radices)):
        shift = f"nv_value_{j}-nv_delta_{j}"
        assert code.count(shift) == 1
        code = code.replace(shift, f"nv_value_{j}")
    yield "drop", code + host
    if len(radices) > 1:
        code = normal["defer"]
        for j, r in enumerate(radices):
            gate = f"if (0<nv_z_{j} && nv_z_{j}<{r}) nv_z_{j}-="
            assert code.count(gate) == 1
            code = code.replace(gate, f"nv_z_{j}-=")
        yield "stale", code + host


def execute(exe, cc, san, code, payload):
    flags = ["-O3", "-march=native", "-std=c11"]
    if san:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, *flags, "-x", "c", "-", "-o", exe], input=code.encode(), check=True, timeout=60)
    if san:
        for name in ("fn_work", "main"):
            body = sp.check_output(["objdump", "-d", "--disassemble="+name, exe], timeout=30)
            assert all(x in body for x in (b"__asan_report_", b"__ubsan_handle_")), (cc, name)
    p = sp.run([exe], input=payload, capture_output=True, timeout=30,
               env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    assert p.returncode == 0 and not p.stderr, (p.returncode, p.stderr[:500])
    rows = [tuple(map(int, row.split())) for row in p.stdout.splitlines()]
    assert p.stdout == "".join(" ".join(map(str, row))+"\n" for row in rows).encode()
    return rows


def run(root, san):
    for op, radices in SPECS:
        payload, outputs, kinds = cases(op, radices)
        assert len(outputs) == {1: 350, 2: 1006, 3: 1354}[len(radices)]
        assert set(kinds) == {"none", "early", "full"}
        for mode, code in versions(op, radices):
            for cc in ("gcc", "clang"):
                got = execute(root/"probe", cc, san, code, payload)
                changes = [0] * len(radices)
                for i, (row, want) in enumerate(zip(got, outputs, strict=True)):
                    if mode in ("drop", "stale"):
                        assert len(row)+1 == len(want) and row[0] == want[1]
                        for j in range(len(radices)):
                            pos = 1+2*j
                            changes[j] += row[pos:pos+2] != want[pos+1:pos+3]
                    else:
                        expected = want if mode == "depth" else want[1:]
                        assert row == expected, (op, mode, cc, i, row, expected)
                if mode in ("drop", "stale"):
                    assert all(changes)
                    print(op, radices, cc, len(got), dict(kinds), mode, changes, flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        run(Path(work), args.sanitize)
