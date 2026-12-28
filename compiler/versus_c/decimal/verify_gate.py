"""Check recognition, emitted C and both execution paths of the decimal experiment."""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

import compare
from ir01 import optimize
from syntax01 import Error
import judge

LLVM = compare.COMPILER / "versus_c/llvm01"
sys.path.insert(0, str(LLVM))
import digit_cases
from digit_check import driver, encode, mutations
from interval_check import extended

# Only the fixed templates. The position of a binary expression is its first token.
ATOM = re.compile(r"(?m)(?<= [/%] )\d+$")
POWER = dict(applied=False, reason="power of two")
ORIGINALS = {
    "close": ((2097152,), (0, "!=", 0), (1,)),
    "direct": ((1048576, 1048576), (0, ">", 0), (0, 1)),
}


def site(source, offset):
    return f"{source.count(chr(10), 0, offset)+1}:{offset-source.rfind(chr(10), 0, offset)}"


def change(source, edits):
    result, start, operands = "", 0, []
    for i, match in enumerate(ATOM.finditer(source)):
        result += source[start:match.start()]
        word = edits.get(i, match[0])
        pos = len(result) + len(word) - len(word.lstrip("( \n"))
        result += word
        operands.append([site(result, pos), int(word) if word.isdecimal() else None])
        start = match.end()
    assert edits.keys() <= set(range(len(operands)))
    return result + source[start:], operands


def generate(source, mode):
    with compare.compiler(mode):
        units, errors = [], []
        for digits in (False, True):
            try:
                comp, _ = optimize(source, compact=True, library=True, digits=digits)
                units.append(comp.build(True))
            except Error as err:
                errors.append(str(err))
        if errors:
            assert len(errors) == 2 and errors[0] == errors[1], errors
            return errors[0]
        decision = comp.trace["work"]["digits"]
        assert decision["applied"] == (units[0] != units[1]), decision
        ir = comp.graphs["work"]
        literals = {v.site: (v.tag, v.type) for v in ir.ops if v.op == "literal"}
        for m in ATOM.finditer(source):
            assert literals[site(source, m.start())] == (m[0], "i32")
        return *units, decision


def verify(source, live):
    versions = {m: generate(source, m) for m in ("base", "value")}
    if live:
        actual = generate(source, "live")
        assert actual == versions[live], (live, source)
        versions[live] = actual
    old, new = versions.values()
    assert not isinstance(old, str) and not isinstance(new, str), source
    assert old[0] == new[0], source
    return old, new


def mismatch(operands):
    return dict(applied=False, reason="same radix", operands=operands)


def applicable(source, live, reference=None):
    """The D134 reader sees the first spelling mismatch independently of the IR."""
    values = list(map(int, ATOM.findall(source)))
    assert len(values) in (4, 8)
    bases = values[::4]
    assert values == [x for x in bases for _ in range(4)]
    _, operands = judge.sites("S" if len(bases) == 1 else "T", source)
    old, new = verify(source, live)
    if reference:
        assert new == reference, source
    facts = new[2]
    assert facts["applied"] and facts["radices"] == bases
    assert facts["window_pairs"] == 1024 and facts["fallback"] == "checked"
    assert facts["variant"] == "window" and facts["pair_limit_exclusive"] == min(bases)
    assert f"if (nv_pairs < {min(bases)})" in new[1]
    if operands:
        assert old[2] == mismatch(operands)
    else:
        assert old == new
    return old, new


def masks(live):
    totals = Counter()
    sources = [compare.cases.canonical(t, i) for t in ("S", "T") for i in range(6)]
    for name, spec in ORIGINALS.items():
        source = (LLVM / f"{name}.nova").read_text()
        assert source == digit_cases.program(*spec)
        sources.append(source)
    for source in sources:
        words = ATOM.findall(source)
        reference = None
        for mask in range(1 << len(words)):
            edits = {i: "0"+word for i, word in enumerate(words) if mask & (1 << i)}
            text, _ = change(source, edits)
            old, new = applicable(text, live, reference)
            if mask == 0:
                reference = new
            totals["both" if old[2]["applied"] else "new"] += 1
    assert totals == {"both": 42, "new": 1862}, totals
    print("masks", dict(totals), flush=True)


def directed(live):
    for power in range(1, 31):
        word = str(1 << power)
        src = compare.sources()["S"].replace("524288", word)
        _, canonical = applicable(src, live)
        padded, _ = change(src, {0: "0"+word, 1: word.zfill(100), 3: "000"+word})
        applicable(padded, live, canonical)

    def rejected(edits, first, second=None):
        text, args = change(src, edits)
        old, new = verify(text, live)
        for out, reason in zip((old, new), (first, second if second is not None else first)):
            expected = POWER if reason == "power" else mismatch(args[reason:reason+4])
            assert out[2] == expected, (out[2], expected)
        count["refusal"] += 1

    count = Counter()
    src = compare.sources()["T"]
    for i, word in enumerate(ATOM.findall(src)):
        start = 4*(i//4)
        for bad in ("0", "000", "0131072", "(-1)", "line.pay",
                    f"(\n   {word} + 0\n   )"):
            rejected({i: bad}, start)
            if start:
                rejected({0: "0262144", i: bad}, 0, 4)
        for bad, msg in ((word.zfill(101), "literal out of range"),
                         ("2147483648", "literal out of range"),
                         ("absent", "unknown variable absent")):
            text, args = change(src, {0: "0262144", i: bad})
            expected = f"{args[i][0]}: E_TYPE: {msg}"
            for mode in ("base", "value", "live"):
                assert generate(text, mode) == expected
            count["invalid"] += 1
    for word in ("line.pay", "(-1)", "(131072 + 131072)"):
        rejected(dict.fromkeys(range(4), word), 0)
    for value in (0, 1, 3, 1023, 2**30 + 1, 2**31 - 1):
        words = {i: str(value) for i in range(4)}
        rejected(words, "power")
        rejected({**words, 1: "0"+str(value), 6: "17"}, 0, "power")
        rejected({0: "0262144", **{i+4: w for i, w in words.items()}}, 0, "power")
    for task in ("S", "T"):
        for i in range(6):
            text = compare.cases.draft(task, i)
            _, args = judge.sites(task, text)
            old, new = verify(text, live)
            assert args and old == new and new[2] == mismatch(args)
            count["drafts"] += 1
    for text in mutations():
        old, new = verify(text, live)
        assert old == new and not old[2]["applied"]
        count["D130"] += 1
    for before, after, reason in (
        ("i32 = 0", "i32 = 00", "zero digits"),
        ("count + 1", "count + 01", "unit counter"),
        ("line.fuel /", "line.pay /", "same summand"),
    ):
        text = compare.padded(src).replace(before, after, 1)
        old, new = verify(text, live)
        assert old == new and old[2] == dict(applied=False, reason=reason)
        count["earlier"] += 1
    text = compare.padded(src).replace("l1: partL1", "l1: partL2", 1)
    old, new = verify(text, live)
    assert old[2]["reason"] == "same radix" and new[2]["reason"] == "only reduced values"
    print("powers 30, later refusal 1", dict(count), flush=True)


def programs(tmp, cc, san, pair, host, two=False):
    flags = ["-DTWO_SUMS"] if two else []
    if san:
        flags.extend(judge.SAN)
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    apps = [tmp/"base", tmp/"value"]
    for app, result in zip(apps, pair, strict=True):
        sp.run([cc, "-O2", "-std=c11", *flags, "-x", "c", "-", "-o", app],
               input=(result[1]+"\n"+host).encode(), timeout=60, check=True)
    return apps


def run(apps, data, want):
    for app in apps:
        p = sp.run([app], input=data, capture_output=True, timeout=30)
        assert (p.returncode, p.stdout, p.stderr) == want, (app, p.returncode, p.stderr[:500])


def native(tmp, cc, san, live):
    host = (compare.RADIX / "observe.c").read_text()
    totals = Counter()
    for task, src in compare.sources().items():
        other = compare.cases.canonical(task, 5)
        wide = {i: n.zfill(100-i) for i, n in enumerate(ATOM.findall(other))}
        for original, text in ((src, compare.padded(src)), (other, change(other, wide)[0])):
            pair = applicable(text, live, applicable(original, live)[1])
            assert not pair[0][2]["applied"]
            apps = programs(tmp, cc, san, pair, host, task == "T")
            positions, _ = judge.sites(task, text)
            result = judge.execute(task, apps, positions)
            returns, stops = (209, 4) if task == "S" else (387, 11)
            assert result == dict(status="ok", returned=returns, trapped=stops), result
            totals[task] += returns
            totals[task+" traps"] += stops

    # Two bad divisors reachable on the same pair. The first is in the second sum.
    src = compare.padded(compare.sources()["T"])
    text, operands = change(src, {4: "00", 5: "0"})
    pair = verify(text, live)
    assert pair[1][2] == mismatch(operands[4:])
    apps = programs(tmp, cc, san, pair, host, True)
    pos = site(text, text.index("line.pay /"))
    run(apps, judge.packet("T", [(0, 0, 1, 2), (1, 1, 0, 0)]),
        (-signal.SIGABRT, b"", f"{pos}: Nova trap: zero divisor\n".encode()))
    totals["zero divisor"] += 1

    for name, spec in ORIGINALS.items():
        source = (LLVM / f"{name}.nova").read_text()
        pair = applicable(compare.padded(source), live, applicable(source, live)[1])
        apps = programs(tmp, cc, san, pair, driver(len(spec[0])))
        buf, answers = bytearray(), bytearray()
        for rows in extended(min(spec[0])):
            result = digit_cases.evaluate(rows, *spec)
            assert not isinstance(result, str)
            buf.extend(encode(rows))
            answers.extend((" ".join(map(str, result))+"\n").encode())
            totals[name] += 1
        run(apps, buf, (0, answers, b""))
    print(cc, "ASan/UBSan" if san else "plain", "per mode", dict(totals), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", choices=("base", "value"))
    parser.add_argument("--static", action="store_true")
    args = parser.parse_args()
    directed(args.live)
    masks(args.live)
    if not args.static:
        with TemporaryDirectory() as work:
            for cc in ("gcc", "clang"):
                for san in (False, True):
                    native(Path(work), cc, san, args.live)
