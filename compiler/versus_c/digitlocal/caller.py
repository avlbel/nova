"""Call D130 twice from a Nova owner, then compare every field and the first trap."""
from argparse import ArgumentParser
from collections import Counter
import os
from pathlib import Path
import signal
from struct import pack
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

import local_scan
import ir01
import judge
from verify_local import check_scan
from verify_gate import site

CAP = 4097
SMALL = {"S": (8,), "T": (8, 16)}
CLIENT = """
struct Result {
    before: Stats
    after: Stats
    intact: bool
}

fn same(a: &Array<Entry>, b: &Array<Entry>, index: usize, replacement: Entry) -> bool {
    if a.len != b.len { return false }
    var i: usize = 0
    while i < a.len {
        var want = b[i]
        if i == index { want = replacement }
        let row = a[i]
        if DIFFERENT { return false }
        i = i + 1
    }
    return true
}

fn probe(source: &Array<Entry>, index: usize, replacement: Entry) -> Result {
    var owned = Array<Entry>()
    var i: usize = 0
    while i < source.len {
        owned.push(source[i])
        i = i + 1
    }
    let before = work(&owned)
    let first = same(&owned, source, source.len, replacement)
    if index < owned.len { owned[index] = replacement }
    let after = work(&owned)
    let second = same(&owned, source, index, replacement)
    return Result { before: before, after: after, intact: first && second }
}
"""


def program(task, bases):
    src = local_scan.compare.sources()[task]
    for old, new in zip(judge.BASES[task], bases, strict=True):
        src = src.replace(str(old), str(new))
    fields = ("shift", "net") if task == "S" else ("start", "end", "fuel", "pay")
    test = " || ".join(f"row.{f} != want.{f}" for f in fields)
    return src + CLIENT.replace("DIFFERENT", test)


def variants(src, bases):
    c, _ = ir01.optimize(src, library=True, compact=True)
    control = c.build(True)
    assert "digits" not in c.trace["work"] and "nv_pairs" not in control
    yield "opt", control
    for mode in local_scan.MODES:
        with local_scan.compiler(mode):
            c, _ = ir01.optimize(src, library=True, compact=True, digits=True)
            code = c.build(True)
        facts = {k: v["digits"] for k, v in c.trace.items()}
        assert [k for k, v in facts.items() if v["applied"]] == ["work"]
        work = facts["work"]
        assert work["radices"] == list(bases) and work["pair_limit_exclusive"] == min(bases)
        assert work["window_pairs"] == 1024 and work["fallback"] == "checked"
        if mode == "window":
            window, decisions = code, facts
        else:
            assert facts == decisions
            check_scan(window, code, mode=mode)
        yield mode, code


def cases(task, small):
    bases = judge.BASES[task]
    zero = (0,) * len(bases)
    edge = (judge.LOW, judge.HIGH)[:len(bases)]

    def row(i, words=zero):
        return judge.event(task, i, words)

    # A nonempty success before every failing probe. The edit removes a hit.
    yield [row(0, edge), row(1)], 0, row(1)
    if not small:
        for rows in judge.samples(task):
            i = len(rows) // 2
            key = -1 if rows and rows[i][0] == 0 else 0
            yield rows, i, row(key, edge)
    else:
        yield [], 0, row(0)
        yield [row(1)], 0, row(0, edge)

    # On a long input, move from a closed suffix to 1024 unresolved pairs.
    for sign in (-1, 1):
        close = tuple(sign * (-1)**j * (r-1) for j, r in enumerate(bases))
        for n in (7, 8, 9, 10, CAP):
            rows = [row(i) for i in range(n)]
            rows[0], rows[1], rows[-2] = row(0, edge), row(0, edge), row(n-2, close)
            yield rows, n-2, row(n-2)

    # Copy must fail before work, even if the arithmetic would also fail.
    yield [row(i, edge) for i in range(CAP+1)], 0, row(0)
    if small:
        # All high digits at INT32_MIN. Fail on the quotient or on the carry,
        # in both groups at once or in the second group only.
        limit = max(bases)
        words = tuple(judge.LOW * r // limit for r in bases)
        for carry in (False, True):
            rows = [row(i, words) for i in range(limit)]
            if carry:
                rows.append(row(limit, tuple(1-r for r in bases)))
            k = len(rows)
            for start in range(len(bases)):
                bad = row(k, tuple(0 if j < start else -1 if carry else -r
                                   for j, r in enumerate(bases)))
                yield rows + [row(k), row(k+1)], k, bad
                yield rows + [bad, row(k+1)], k, row(k)


def suite(task, src, small):
    positions, _ = judge.sites(task, src)
    push = site(src, src.index("owned.push"))
    good, output, stops = bytearray(), bytearray(), []
    count = Counter()
    for rows, i, replacement in cases(task, small):
        data = pack("<II", len(rows), i) + b"".join(
            pack(judge.FORMAT[task], *r) for r in [*rows, replacement])
        if len(rows) > CAP:
            why = f"{push}: Nova trap: stack capacity"
            count["stack"] += 1
        else:
            stage = "first"
            try:
                before = judge.expected(task, rows)
                edited = rows.copy()
                if edited:
                    edited[i] = replacement
                stage = "second"
                after = judge.expected(task, edited)
            except OverflowError as error:
                why = f"{positions[error.args[0]]}: Nova trap: overflow"
                count[stage] += 1
            else:
                good.extend(data)
                for answer in (before, after):
                    output.extend((" ".join(map(str, answer))+"\n").encode())
                if not count["ok"]:
                    prefix, printed = bytes(good), bytes(output)
                count["ok"] += 1
                count["changed"] += before != after
                count["fallback"] += len(rows) > min(judge.BASES[task])
                continue
        stops.append((prefix + data, (-signal.SIGABRT, printed, (why+"\n").encode())))
    assert count["stack"] == 1 and count["changed"]
    assert count["fallback"] == (6 if small else 0)
    assert count["first"] == count["second"] == (2*len(judge.BASES[task]) if small else 0)
    return [(bytes(good), (0, bytes(output), b"")), *stops], count


def check(app, code, tests, task, cc, san, objdump):
    opts = ["-DTWO_SUMS"] if task == "T" else []
    if san:
        opts += [*judge.SAN, "-fno-omit-frame-pointer"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            opts += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    sp.run([cc, "-O2", "-std=c11", f"-DNOVA_CAP={CAP}", *opts, "-x", "c", "-", "-o", app],
           input=code.encode(), check=True, timeout=60)
    if objdump:
        body = sp.check_output(["objdump", "--disassemble=fn_work", app], timeout=30)
        assert b"<fn_work>:" in body
        for marker in (b"__asan_report_", b"__ubsan_handle_"):
            assert (marker in body) == san, (app.name, cc, san, marker)
    for i, (data, want) in enumerate(tests):
        p = sp.run([app], input=data, capture_output=True, timeout=30)
        assert (p.returncode, p.stdout, p.stderr) == want, (
            app.name, cc, san, i, p.returncode, p.stderr[:500], p.stdout[-100:])


def run(tmp, objdump):
    host = Path(__file__).with_suffix(".c").read_text()
    for task in "ST":
        for small in (False, True):
            bases = (SMALL if small else judge.BASES)[task]
            src = program(task, bases)
            with patch.dict(judge.BASES, {task: bases}):
                tests, count = suite(task, src, small)
            for mode, code in variants(src, bases):
                for cc in ("gcc", "clang"):
                    for san in (False, True):
                        check(tmp / mode, code+"\n"+host, tests, task, cc, san, objdump)
                print(task, bases, mode, "gcc clang plain ASan/UBSan per build", dict(count), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--objdump", action="store_true", help="check sanitizer calls in fn_work")
    args = parser.parse_args()
    if not __debug__:
        parser.error("use Python without -O")
    with TemporaryDirectory() as work:
        run(Path(work), args.objdump)
