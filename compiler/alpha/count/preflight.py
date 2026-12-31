"""Exercise the A7 compiler on frozen W and N, using A5 models and fresh builds."""
from collections import Counter
import itertools
import json
from pathlib import Path
import resource
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from candidate import generate, MODES, Candidate
from controls import controls, NEGATIVE

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / "clients"
sys.path.insert(0, str(LAB))
from judge import ENV, data, trial, build, run
from measure import digest, clients, manual

NEIGHBORS = {
    "03": ("count", "last", "15:36"),
    "04": ("count", "previous", "14:23"),
    "07": ("n", "prev", "14:19"),
    "08": ("count", "last", "15:36"),
    "09": ("n", "prev", "14:19"),
    "11": ("count", "last", "15:36"),
}
M = 2 ** 64 - 1
SOURCES = {"wc": HERE.parent / "wc.nova"}
SOURCES.update({key: LAB / f"submissions/{key}-1.nova" for key in NEIGHBORS})
TARGETS = {"wc": MODES, **{key: ("plain", "both") for key in NEIGHBORS}}
C = ("byte", "wide")
CONFIG = [("gcc", False), ("clang", False), ("gcc", True), ("clang", True)]


def trap(site, message="overflow"):
    return -signal.SIGABRT, b"", f"{site}: Nova trap: {message}\n".encode()


def check(exe, payload, expected, *args):
    p = sp.run([exe, *map(str, args)], input=payload, capture_output=True, timeout=20, env=ENV)
    got = p.returncode, p.stdout, p.stderr
    if got != expected:
        raise AssertionError((exe, args, payload[:32], expected, p.returncode,
                              p.stdout[:120], p.stderr[:240]))


def words(data, lines, count, size, inside):
    for c in data:
        if c == 10:
            if lines == 0:
                return trap("18:32")
            lines -= 1
        new = c not in b" \t\n\v\f\r"
        if new and not inside:
            if count == 0:
                return trap("20:44")
            count -= 1
        inside = int(new)
    if size < len(data):
        return trap("24:15")
    return 0, f"{M-lines} {M-count} {M-size+len(data)} {inside}\n".encode(), b""


def edge_cases(key):
    if key == "wc":
        for data in (b"", b" ", b"\n", b"A", b"\na", b"a\n", b"\n\n", b"aa a", b"\r\0\xff\t"):
            for args in itertools.product((0, 1, 6), (0, 1, 6), (0, 6), (0, 1)):
                yield data, args, words(data, *args)
    else:
        for data in (b"", b"\0", b"\xff", b"ab", b"aaa", b"\0\0\xff\xff"):
            for room, prev in itertools.product((0, 1, 5), (0, 97, 255, 256)):
                hits = sum(x == y for x, y in zip([prev, *data], data))
                last = data[-1] if data else prev
                expected = (trap(NEIGHBORS[key][2]) if hits > room else
                            (0, f"{M-room+hits} {last}\n".encode(), b""))
                yield data, (room, prev, 0, 0), expected


def flags(key):
    if key == "wc":
        return []
    first, second, _ = NEIGHBORS[key]
    return [f"-DCOUNT=f_{first}", f"-DLAST=f_{second}"]


def verify_edges(exe, key, unit, cc, san):
    source = b"#define main stream_main\n" + unit + b"\n" + (HERE / "edge.h").read_bytes()
    build(exe, source, cc, san, flags(key))
    counts = Counter()
    for payload, args, expected in edge_cases(key):
        check(exe, payload, expected, *args)
        counts[expected[2].decode().split(": Nova")[0] or "ok"] += 1
    if key == "wc":
        build(exe, unit, cc, san, ["-DNOVA_STREAM_OUT=4", "-DNOVA_STREAM_BLOCK=1"])
        check(exe, b"\x00\n", trap("32:9", "stack capacity"))
        counts["stack"] += 1
    return counts


def short_circuit(exe):
    # The right-hand sides would trap if evaluated on the skipped path.
    for source, arg, pos, message in [(NEGATIVE[10], "false", "4:18", "index out of range"),
                                      (NEGATIVE[11], "true", "4:18", "zero divisor")]:
        for mode in ("plain", "both"):
            unit = Candidate(source, mode).build(True)
            for flag in ("true", "false"):
                code = unit + f"""
int main(void) {{
    Array_0_usize empty = {{0}};
    size_t n = fn_total({flag}, &empty);
    return n == (size_t){flag} ? 0 : 1;
}}
"""
                build(exe, code.encode(), "gcc", False)
                expected = (0, b"", b"") if flag == arg else trap(pos, message)
                check(exe, b"", expected)


def preflight(tmp):
    controls()
    exe = tmp / "test"
    short_circuit(exe)
    known = {(r["task"], r["variant"]): r["sha256"]
             for r in map(json.loads, (LAB / "verified.jsonl").read_text().splitlines())}
    assert set(SOURCES.values()) - {SOURCES["wc"]} == {p for (t, _), p in clients().items() if t == "N"}
    for task in "WN":
        samples = list(data(task, True))
        for base in C:
            manual(task, base, exe)
            sha = digest(exe.read_bytes())
            assert sha == known[task, base]
            assert trial(exe, samples, all_inputs=True) == 358
            print(json.dumps(dict(task=task, variant=base, sha256=sha, full=358),
                             sort_keys=True), flush=True)
        for key, path in SOURCES.items():
            if task != ("W" if key == "wc" else "N"):
                continue
            src = path.read_text()
            baseline = run([sys.executable, "-BS", HERE.parents[1] / "nova01.py",
                            "--stream", "--emit-c", path])
            for mode in TARGETS[key]:
                c, unit = generate(src, mode)
                if mode == "plain":
                    before = c.info
                    assert unit == baseline
                assert c.info == before
                inc = [site for _, tag, site in c.effects if tag == "increment"]
                expect = ["18:32", "20:44"] if key == "wc" else [NEIGHBORS[key][2]]
                assert inc == (expect if mode in ("both", "update") else [])
                assert len(c.effects)-len(inc) == (3 if mode in ("logic", "both") and key == "wc" else 0)
                row = dict(task=task, variant=key + "-" + mode, source=digest(path.read_bytes()),
                           c11=digest(unit), effects=c.effects, checks=[])
                for cc, san in CONFIG:
                    build(exe, unit, cc, san)
                    if cc == "gcc" and not san:
                        row["sha256"] = digest(exe.read_bytes())
                        if key == "wc" and mode == "plain":
                            assert row["sha256"] == known["W", "nova"]
                    n = trial(exe, samples, all_inputs=not san)
                    assert n == (112 if san else 358), (key, mode, cc, san, n)
                    counts = verify_edges(exe, key, unit, cc, san)
                    row["checks"].append(dict(cc=cc, san=san, streams=n, edges=counts))
                print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with TemporaryDirectory() as work:
        preflight(Path(work))
