"""Different source shapes with a Nova caller. All checks use independent expected arrays."""
import argparse
from array import array
from itertools import product
import os
from pathlib import Path
from random import Random
import subprocess as sp
import tempfile

import lower
from ir01 import optimize

MAX = 2**64 - 1
POSITIVE = ("pos > 0", "0 < pos", "pos != 0", "0 != pos")
ZERO = ("pos <= 0", "0 >= pos", "pos == 0", "0 == pos")
TASKS = range(12)


def source():
    pieces = []
    calls = []
    for case in TASKS:
        if case < 8:
            if case < 4:
                test = f"{POSITIVE[case]} && (word < last || word == cut)"
                yes, no = "last", "tag"
            else:
                test = f"{ZERO[case-4]} || (last == word && word != cut)"
                yes, no = "word", "pos + 1"
            update = f"""if {test} {{
            out[pos] = {yes}
        }} else {{
            out[pos] = {no}
        }}
        last = word"""
        else:
            test = "last >= cut || word == tag" if case < 10 else "word > cut && last != tag"
            yes, no = ("last + 1", "0") if case % 2 else ("0", "last + 1")
            update = f"""if {test} {{
            last = {yes}
        }} else {{
            last = {no}
        }}
        out[pos] = last"""
        guard = ("out.len > pos && pos < data.len" if case % 2
                 else "pos < out.len && data.len > pos")
        pieces.append(f"""fn write{case}(out: &mut Array<usize>, cut: usize,
               data: &Array<usize>, tag: usize) -> usize {{
    var last: usize = 0
    var pos: usize = 0
    while {guard} {{
        let word = data[pos]
        {update}
        pos = pos + 1
    }}
    return pos
}}
""")
        call = f"return write{case}(out, cut, data, tag)"
        calls.append(f"if which == {case} {{ {call} }}" if case < 11 else call)
    pieces.append("""fn dispatch(which: usize, data: &Array<usize>, out: &mut Array<usize>,
               tag: usize, cut: usize) -> usize {
    """ + "\n    ".join(calls) + "\n}\n")
    return "".join(pieces)


def model(case, xs, n, cut, tag):
    result = []
    for pos, x in enumerate(xs[:n]):
        if case < 4:
            value = xs[pos-1] if pos and (xs[pos-1] > x or cut == x) else tag
        elif case < 8:
            value = pos+1 if pos and (xs[pos-1] != x or cut == x) else x
        else:
            length = result[-1] if result else 0
            keep = ((length < cut and x != tag) if case < 10 else
                    (x <= cut or length == tag))
            value = length+1 if keep != bool(case%2) else 0
        result.append(value)
    return result


def vectors():
    words = (0, 1, 2, MAX)
    for n in range(4):
        yield from product(product(words, repeat=n), range(5), words, words)
    rng = Random(201733)
    for n, cut, tag in product((31,32,33,255,256,257), (0,7,MAX), (1,MAX)):
        xs = [rng.choice([0, cut, tag, MAX, rng.getrandbits(64)]) for _ in range(n)]
        for m in (1,n-1,n,n+1):
            yield xs,m,cut,tag


def packet():
    words = array("Q")
    count = 0
    for xs, m, cut, tag in vectors():
        for case in TASKS:
            result = model(case, xs, m, cut, tag)
            assert len(result) == min(len(xs), m)
            words.extend([case, len(xs), m, cut, tag, *xs, *result])
            count += 1
    return words.tobytes(), count


def programs():
    text = source()
    yield "opt", optimize(text, compact=True, library=True)[0].build(True)
    for mode in lower.MODES:
        unit, decisions = lower.generate(text, mode)
        assert not decisions["dispatch"]["applied"]
        assert {k for k,v in decisions.items() if v["applied"]} == {f"write{i}" for i in TASKS}, decisions
        yield mode, unit


def check(cc, san):
    flags = ["-O3","-std=c11","-march=native"]
    if san:
        flags += ["-fsanitize=address,undefined","-fno-sanitize-recover=all","-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
    raw, n = packet()
    driver = Path(__file__).with_suffix(".c").read_text()
    with tempfile.TemporaryDirectory() as work:
        app = Path(work)/"app"
        for mode, unit in programs():
            sp.run([cc, *flags, "-x", "c", "-", "-o", app], check=True,
                   input=(unit+driver).encode(), timeout=60)
            p = sp.run([app], input=raw, capture_output=True, timeout=30,
                       env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
            assert (p.returncode, p.stdout, p.stderr)==(0,f"{n}\n".encode(),b""), (
                cc, mode, san, p.returncode, p.stdout, p.stderr[:300])
            print(cc, mode, "sanitize", san, "dispatch", n)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cc", choices=("gcc","clang"), default="gcc")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--static", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.sanitize and args.static:
        parser.error("keep assertions, sanitize only when executing")
    if args.static:
        print([mode for mode, _ in programs()])
    else:
        check(args.cc, args.sanitize)
