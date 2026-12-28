"""Verify the closed forward scan against the installed window and two models."""
import argparse
from pathlib import Path
import re
import signal
from tempfile import TemporaryDirectory
from unittest.mock import patch

import candidate
import verify_gate as gate
import digit_check
import ir01
import judge


MODES = ("window", "mask")
GENERATE = gate.generate


def check_scan(window, mask):
    """Derive the only allowed diff from the existing C, including its names."""
    head = "} else {\nfor (size_t nv_i=0;nv_i<nv_stop;++nv_i) {\n"
    prefix, rest = window.split(head)
    body, tail = rest.split("\n}\n}\n}", 1)
    test, inc, *adds = body.splitlines()
    condition = re.fullmatch(r"if \((.*)\) \{", test)[1]
    counter = re.fullmatch(r"\+\+(v_\w+);", inc)[1]
    want = [f"const int32_t nv_take=({condition});", f"{counter}+=(size_t)nv_take;"]
    assert adds
    for i, add in enumerate(adds):
        x = re.fullmatch(rf"nv_total_{i}\+=(v_\w+->data\[nv_i\]\.f_\w+);", add)[1]
        want.append(f"nv_total_{i}+=({x} & -nv_take);")
    assert mask == prefix + head + "\n".join(want) + "\n}\n}" + tail


def pair(text):
    versions = []
    for mode in MODES:
        with candidate.compiler(mode):
            versions.append(GENERATE(text, "live"))
    old, new = versions
    if isinstance(old, str) or not old[2]["applied"]:
        assert old == new, text
    else:
        assert old[0] == new[0] and old[2] == new[2], text
        assert new[2]["variant"] == "window" and new[2]["fallback"] == "checked"
        check_scan(old[1], new[1])
    return versions


def static():
    # Keep decimal's independent spelling/value checks. At each live call
    # inspect both scans and give the harness the unmodified window.
    def checked(source, mode):
        return pair(source)[0] if mode == "live" else GENERATE(source, mode)

    with patch.object(gate, "generate", checked):
        gate.directed("value")
        gate.masks("value")
    renamed = (gate.digit_cases.DIRECT.replace("work", "reduce")
               .replace("th", "upper").replace("stock", "delta"))
    (old, first), (new, second) = [emit(renamed, mode) for mode in MODES]
    decision = first["reduce"]["digits"]
    assert decision == second["reduce"]["digits"] and decision["variant"] == "window"
    check_scan(old, new)


def emit(source, mode):
    # Adapter for D130, including functions other than work.
    with candidate.compiler(mode):
        comp, _ = ir01.optimize(source, compact=True, library=True, digits=True)
        return comp.build(True), comp.trace


def edges(task):
    """Close at a chosen distance from the end or leave it to the open scan."""
    bases = judge.BASES[task]
    low, high = judge.LOW, judge.HIGH
    words = [(low, high), (low, high), (high, low), (high, low), (low, -1), (0, high)] * 64
    # Skip indices divisible by three. Each extreme is both included and
    # excluded, with different totals for the two fields and their complements.
    prefix = [judge.event(task, 2*i//3, x[:len(bases)]) for i, x in enumerate(words)]
    hits = 2*len(prefix)//3
    for distance in (1, 1023, 1024, 1025):
        for sign in (-1, 1):
            close = tuple(sign * (-1)**j * (r-1) for j, r in enumerate(bases))
            zero = (0,) * len(bases)
            rows = prefix + [judge.event(task, hits + i, close if not i else zero)
                             for i in range(distance + 1)]
            expected = judge.expected(task, rows)
            assert expected[0] == hits + distance
            yield judge.packet(task, rows), (" ".join(map(str, expected)) + "\n").encode()


def radix(tmp, cc, san):
    host = (gate.compare.RADIX / "observe.c").read_text()
    returned = trapped = 0
    for task, source in gate.compare.sources().items():
        other = gate.compare.padded(gate.compare.cases.canonical(task, 5))
        other = (other.replace("items", "samples").replace("net", "balance")
                 .replace("fuel", "load").replace("pay", "delta").replace("count", "hits"))
        for text, client in ((source, host), (other, host.replace("f_count", "f_hits"))):
            versions = pair(text)
            assert versions[0][2]["applied"]
            apps = gate.programs(tmp, cc, san, versions, client, task == "T")
            positions, _ = judge.sites(task, text)
            got = judge.execute(task, apps, positions)
            n, errors = (209, 4) if task == "S" else (387, 11)
            assert got == dict(status="ok", returned=n, trapped=errors), got
            returned += n
            trapped += errors
            for data, want in edges(task):
                gate.run(apps, data, (0, want, b""))
                returned += 1

    t = gate.compare.padded(gate.compare.sources()["T"])
    text, operands = gate.change(t, {4: "00", 5: "0"})
    versions = pair(text)
    assert versions[0][2] == gate.mismatch(operands[4:])
    apps = gate.programs(tmp, cc, san, versions, host, True)
    pos = gate.site(text, text.index("line.pay /"))
    gate.run(apps, judge.packet("T", [(0, 0, 1, 2), (1, 1, 0, 0)]),
             (-signal.SIGABRT, b"", f"{pos}: Nova trap: zero divisor\n".encode()))
    print(cc, "san" if san else "plain", "S/T per mode", returned, trapped + 1, flush=True)


def d130(tmp, san):
    # The original suite includes direct. Also run the close program.
    specs = [*gate.digit_cases.cases(), gate.ORIGINALS["close"]]
    for spec in specs:
        versions = pair(gate.digit_cases.program(*spec))
        assert versions[0][2]["radices"] == list(spec[0])
    with patch.object(digit_check, "cases", lambda: specs):
        digit_check.test(tmp, san, MODES, emit, gate.extended)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--static", action="store_true")
    args = parser.parse_args()
    static()
    if not args.static:
        with TemporaryDirectory() as work:
            for sanitized in (False, True):
                for compiler in ("gcc", "clang"):
                    radix(Path(work), compiler, sanitized)
                d130(Path(work), sanitized)
