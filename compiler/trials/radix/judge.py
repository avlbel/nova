"""Private D134 check for the restricted S and T repairs, Linux x86-64."""
import argparse
from functools import lru_cache
from itertools import pairwise, product
import json
from pathlib import Path
from random import Random
import re
import signal
from struct import pack
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
LOW, HIGH = -(1 << 31), (1 << 31) - 1
BASES = {"S": (524288,), "T": (262144, 524288)}
FORMAT = {"S": "<ii", "T": "<iiii"}
SAN = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]


def split(x, radix):
    q = abs(x) // radix
    if x < 0:
        q = -q
    return q, x - q * radix


def checked(x, site):
    if not LOW <= x <= HIGH:
        raise OverflowError(site)
    return x


def advance(state, bases, values):
    for j, (r, x) in enumerate(zip(bases, values, strict=True)):
        high, low = 2*j, 2*j+1
        q, rem = split(x, r)
        a = checked(state[high] + q, 3*j)
        b = checked(state[low] + rem, 3*j+1)
        carry, state[low] = split(b, r)
        state[high] = checked(a + carry, 3*j+2)


def expected(task, rows):
    """Count and all signed digits, padded with two zeros for S."""
    bases = BASES[task]
    state = [0]*4
    count = 0
    for a, b in pairwise(rows):
        take = a[0] != b[0] if task == "S" else a[1] < b[0]
        if take:
            count += 1
            advance(state, bases, a[-len(bases):])
    return count, *state


def event(task, i, values):
    return (i, *values) if task == "S" else (i, i, *values)


def samples(task):
    yield []
    if task == "S":
        yield [(LOW, HIGH)]
        yield [(LOW, HIGH), (HIGH, LOW), (HIGH, 7), (0, 5), (LOW, 0)]
    else:
        yield [(LOW, HIGH, HIGH, LOW)]
        # A gap, a touch, an overlap and another gap. Only 1 and 4 count.
        yield [(LOW, -1, HIGH, LOW), (0, 2, 1, 2), (2, 3, 5, 6),
               (1, 4, -7, 11), (HIGH, HIGH, 12, 13)]
    bases = BASES[task]
    edge = [LOW, HIGH, -1, 0, 1]
    for r in bases:
        edge.extend(sign*(r+d) for sign in (-1, 1) for d in (-1, 0, 1))
    # Single words, exact carries and two different decompositions of the
    # same total. Alternate the sign of the second field independently.
    for x, y in product(edge, repeat=2):
        pairs = [(x, y), (y, x), (0, HIGH)]
        yield [event(task, i, pair[:len(bases)]) for i, pair in enumerate(pairs)]
    for sign in (-1, 1):
        for n in (1023, 1024, 1025, 1026, 1027, 2049):
            # An ambiguous suffix of zeros must preserve the prefix sign.
            vals = tuple(sign * (-1)**j * (r-1) for j, r in enumerate(bases))
            zero = (0,)*len(bases)
            rows = [event(task, i, vals if not i else zero) for i in range(n)]
            yield rows
            # Close only the first interval of the two-sum backward scan.
            rows[-2] = event(task, n-2, (sign*(bases[0]-1), *zero[1:]))
            yield rows
    rng = Random(201750 + ord(task))
    for n in (2, 3, 4, 7, 15, 16, 31, 32, 63, 64, 255, 511, 1023, 1024, 1025, 1026, 4097):
        for pool in (edge, [LOW, HIGH, 0], None):
            yield [tuple(rng.choice(pool) if pool else rng.randint(LOW, HIGH)
                         for _ in range(2*len(bases))) for _ in range(n)]


def packet(task, rows, prefix=0):
    # For prefix>0, the first row represents 'prefix' rows keyed 0..prefix-1.
    n = len(rows) + max(0, prefix-1)
    return pack("<II", n, prefix) + b"".join(pack(FORMAT[task], *row) for row in rows)


@lru_cache(maxsize=2)
def short(task):
    buf, answers = bytearray(), []
    for rows in samples(task):
        buf.extend(packet(task, rows))
        answers.append(expected(task, rows))
    return bytes(buf), answers


def long_case(task, hits, words, tail):
    """All pairs selected. A constant prefix admits an exact closed form."""
    bases = BASES[task]
    state = [0]*4
    for j, (x, r) in enumerate(zip(words, bases, strict=True)):
        # With one sign, quotients and carries are monotone. If the last
        # high digit fits, all intermediate ones fit. |raw low| < 2*r.
        q, rem = split(x * hits, r)
        assert LOW <= q <= HIGH
        state[2*j:2*j+2] = q, rem
    rows = [event(task, 0, words)]
    rows.extend(event(task, hits+i, v) for i, v in enumerate([*tail, words]))
    buf = packet(task, rows, hits)
    try:
        for values in tail:
            advance(state, bases, values)
    except OverflowError as error:
        return buf, error.args[0]
    return buf, (hits + len(tail), *state)


def boundaries(task):
    bases = BASES[task]
    for j, r in enumerate(bases):
        def word(x):
            return tuple(x if k == j else 0 for k in range(len(bases)))

        for x, sign in ((LOW, -1), (HIGH, 1)):
            for hits in (r-2, r-1, r):
                yield long_case(task, hits, word(x), [])
            # Maximal low at a high limit, then a step back into range.
            tip = word(sign * (r-1))
            step = word(sign * r)
            back = word(-sign * r)
            yield long_case(task, r, word(x), [tip])
            yield long_case(task, r, word(x), [tip, back])
            # A later cancellation would hide either of these overflows.
            yield long_case(task, r, word(x), [step, back])
            yield long_case(task, r, word(x), [tip, word(sign), back])
    if task == "T":
        # Both high words reach INT32_MIN together. The first failing
        # addition may be in either group or on the carry in fuel.
        a, b = bases
        prefix = LOW // 2, LOW
        yield long_case(task, b, prefix, [(-a, -b)])
        yield long_case(task, b, prefix, [(1-a, 0), (-1, -b)])
        yield long_case(task, b, prefix, [(0, -b), (-a, 0)])


def sites(task, source):
    """Read the fixed template directly. Binary sites begin at the left operand."""
    additions, atoms = [], []
    for line, text in enumerate(source.splitlines(), 1):
        text = text.partition("//")[0]
        m = re.search(r"[/%]\s*(\(?\s*(\d+).*)$", text)
        if not m:
            continue
        atom = m[1].strip()
        atoms.append((atom, [f"{line}:{m.start(2)+1}", int(atom) if atom.isdigit() else None]))
        plus = re.match(r"\s*(\w+)\s*=\s*(\1)\s*\+", text)
        if plus:
            additions.append(f"{line}:{plus.start(2)+1}")
    assert len(atoms) == 4*len(BASES[task]) and len(additions) == 3*len(BASES[task])
    for i in range(0, len(atoms), 4):
        group = atoms[i:i+4]
        if len({s for s, _ in group}) != 1 or not group[0][0].isdigit():
            return additions, [v for _, v in group]
    return additions, None


def generate(task, source):
    if str(ROOT.parents[1]) not in sys.path:
        sys.path.insert(0, str(ROOT.parents[1]))
    from ir01 import optimize
    from syntax01 import Error
    units, errors = [], []
    for digits in (False, True):
        try:
            comp, _ = optimize(source, compact=True, library=True, digits=digits)
            units.append(comp.build(True))
        except Error as e:
            errors.append(str(e))
    if errors:
        assert len(errors) == 2 and errors[0] == errors[1], errors
        return None, None, errors[0]
    decision = comp.trace["work"]["digits"]
    positions, operands = sites(task, source)
    if operands:
        assert decision == dict(applied=False, reason="same radix", operands=operands), decision
    if not decision["applied"]:
        assert units[0] == units[1]
    return units, decision, positions


def stages(task, positions):
    yield short(task)
    buf, answers, traps = bytearray(), [], []
    for data, want in boundaries(task):
        if isinstance(want, int):
            traps.append((data, f"{positions[want]}: Nova trap: overflow"))
        else:
            buf.extend(data)
            answers.append(want)
    yield bytes(buf), answers
    # Each expected abort needs a fresh process, with no preceding stdout.
    yield from traps


def execute(task, apps, positions):
    returned = trapped = 0
    for data, want in stages(task, positions):
        a, b = [sp.run([app], input=data, capture_output=True, timeout=30) for app in apps]
        if (a.returncode, a.stdout, a.stderr) != (b.returncode, b.stdout, b.stderr):
            raise AssertionError((task, "IR modes disagree", a, b))
        stopped = a.returncode == -signal.SIGABRT
        if stopped:
            assert re.fullmatch(rb"\d+:\d+: Nova trap: [^\n]+\n", a.stderr), a.stderr[:500]
        else:
            assert a.returncode == 0 and not a.stderr, (a.returncode, a.stderr[:500])
        if isinstance(want, str) and stopped and not a.stdout and a.stderr == (want+"\n").encode():
            trapped += 1
            continue
        actual = [list(map(int, row.split())) for row in a.stdout.splitlines()]
        if stopped:
            return dict(status="trap", index=returned+trapped+len(actual),
                        reason=a.stderr.decode().strip(),
                        expected=want if isinstance(want, str) else "return")
        if isinstance(want, str):
            return dict(status="wrong", index=returned+trapped, expected=want, actual=actual)
        for ref, row in zip(want, actual, strict=True):
            if list(ref) != row:
                return dict(status="wrong", index=returned, expected=list(ref), actual=row)
            returned += 1
    return dict(status="ok", returned=returned, trapped=trapped)


def grade(task, source, san=False):
    """Run each mode. A disagreement or a broken harness must halt the trial."""
    if not __debug__:
        raise ValueError("use Python without -O")
    units, decision, info = generate(task, source)
    if units is None:
        result = dict(status="rejected", diagnostic=info)
    else:
        driver = (ROOT / "observe.c").read_text()
        with TemporaryDirectory() as work:
            apps = [Path(work)/name for name in ("plain", "digits")]
            for app, unit in zip(apps, units, strict=True):
                flags = ["-DTWO_SUMS"] if task == "T" else []
                sp.run(["gcc", "-O2", "-std=c11", *flags, *(SAN if san else []),
                        "-x", "c", "-", "-o", app],
                       input=(unit+"\n"+driver).encode(), timeout=30, check=True)
            result = execute(task, apps, info)
    return dict(status=result["status"], plain=result, digits=dict(result, decision=decision))


def check(san):
    from cases import canonical, draft
    for task in BASES:
        src = canonical(task)
        result = grade(task, src, san)
        assert result["status"] == "ok" and result["digits"]["decision"]["applied"]
        assert result["plain"]["trapped"] == (4 if task == "S" else 11)
        print(task, json.dumps(result, sort_keys=True), flush=True)
        for pair in range(6):
            _, decision, _ = generate(task, draft(task, pair))
            assert decision["reason"] == "same radix"
        assert grade(task, draft(task, 0), san)["status"] == "wrong"
        assert grade(task, src.replace("524288", "absent", 1), san)["status"] == "rejected"
        assert grade(task, src.replace("524288", "0", 1), san)["status"] == "trap"
    # An applied optimization is neither necessary nor sufficient.
    bad = grade("S", canonical("S").replace("524288", "1048576"), san)
    assert bad["status"] == "wrong" and bad["digits"]["decision"]["applied"]
    src = canonical("T")
    spelling = src.replace("524288", "0524288", 1)
    assert generate("T", spelling)[0][0] == generate("T", src)[0][0]
    for equivalent in (spelling, src.replace("262144", "(131072 + 131072)", 1)):
        result = grade("T", equivalent, san)
        assert result["status"] == "ok" and result["digits"]["decision"]["reason"] == "same radix"
    all_zeroes = src.replace("524288", "0524288")
    assert generate("T", all_zeroes)[1]["applied"]
    print("verified both modes, equivalent spellings and negative controls", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    check(args.sanitize)
