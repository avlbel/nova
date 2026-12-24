"""One function among flat structures. The JSON contract stays anonymous."""

from collections import Counter
import csv
from hashlib import sha256
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import flow_check as flow
import flow_kit
import record_roots_cases as cases
import record_roots_check as probe
import refs_calls
import refs_check as refs
from refs_paths_edits import invoke


def prepared(rows):
    for text, answer in rows:
        assert refs_calls.oracle(text) == answer
        yield text.encode(), answer


def boundaries():
    for i, text in enumerate(cases.excluded(), 1):
        yield text.encode(), "parse" if i == 14 else "profile"
    module = "struct T{}\nfn f(p:&T)->&T{return p}"
    for n in (refs.LIMIT - 1, refs.LIMIT, refs.LIMIT + 1):
        yield module.encode().ljust(n), ("ok", ("p",)) if n <= refs.LIMIT else "size"
    for text in ("struct T{}", "struct T{}\nstruct U{}", module + "\nfn g(){}",
                 module + "\nfn g(q:&T)->&T{return f(q)}"):
        yield text.encode(), "profile"
    for name in ("Z", "Q_" + "a" * 8192):
        text = f"// Пример 🙂\r\nstruct T{{x:bool}}\r\nfn g({name}:&T)->&T{{return {name}}}"
        yield from prepared([(text, ("ok", (name,)))])
    for n in (1, 2, 64, 1024):
        names = [f"q{i}" for i in reversed(range(n))] + ["Z", "a", "_"]
        params = ",".join(name + ":&T" for name in names)
        body = "".join("if false{return " + name + "}\n" for name in names)
        text = f"struct T{{}}\nfn outer({params})->&T{{\n{body}return a}}"
        yield from prepared([(text, ("ok", tuple(sorted(names))))])
    for n in (64, 4096):
        # Deeper than the Python reference parser. Predict by construction.
        text = ("struct T{}\nfn g(z:&T,a:&T)->&T{" + "if true{" * n +
                "return z" + "}else{return a}" * n + "}")
        assert len(text) <= refs.LIMIT
        yield text.encode(), ("ok", ("a", "z"))
    text = "// пример 🙂\r\nstruct T{}\r\nfn g(p:&T)->&T{\r\n return p\r\n return p}"
    yield from prepared([(text, ("E_TYPE", "5:2", "unreachable statement", ()))])


def io_checks(tools):
    raw, answer = next(prepared(cases.directed()))
    for tool in tools:
        refs.verify(tool, raw, answer)
        with open("/dev/full", "wb") as target:
            p = sp.run([tool], input=raw, stdout=target, stderr=sp.PIPE, timeout=15)
            assert p.returncode == 1 and not p.stderr
        fd = os.open(".", os.O_RDONLY)
        try:
            p = sp.run([tool], stdin=fd, capture_output=True, timeout=15)
            assert p.returncode == 1 and not p.stdout and not p.stderr
        finally:
            os.close(fd)
    print("record write and input errors ok", flush=True)


def compare(tools, raw, expected, digest):
    old, other, new, both = [invoke(t, raw) for t in tools]
    assert old == other and new == both
    if old != new:
        assert old == refs.wire(None) and new[0] == 0
    assert new == refs.wire(expected), (raw[:300], expected, new)
    for part in (raw, old[1], new[1]):
        digest.update(len(part).to_bytes(8, "little"))
        digest.update(part)
    return old, new


def files(tools):
    counts, digest = Counter(), sha256()
    with (refs.HERE / "diagnostic-results/refs-corpus.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({row["blob"] for row in rows}) == 120
    for row in rows:
        raw = sp.check_output(["git", "cat-file", "blob", row["blob"]], cwd=refs.HERE)
        assert len(raw) == int(row["bytes"])
        expected = row["new"]
        if row["path"] == "compiler/examples/v01/choose.nova":
            expected = refs_calls.oracle(raw.decode())
            assert expected == ("ok", ("a", "b"))
        before, _ = compare(tools, raw, expected, digest)
        assert before == refs.wire(row["new"])
        counts[expected if isinstance(expected, str) else expected[0]] += 1
    assert counts == {"parse": 2, "bind": 6, "profile": 111, "ok": 1}
    print("files", len(rows), dict(sorted(counts.items())), digest.hexdigest(), flush=True)


def edits(tools, kits):
    # Compare each result with the isolated table pass, including early exits.
    from itertools import islice
    code = flow_kit.emit(kits, probe.program().encode())
    counts, digest = Counter(), sha256()
    rows = probe.edits()
    with tempfile.TemporaryDirectory() as work:
        runners = flow_kit.build(Path(work), code, "record_roots_probe.c", False)
        while block := list(islice(rows, flow.BATCH)):
            args = [item for item, _ in block]
            _, raw = flow.execute(runners, args)
            for request, row in zip(args, flow.decode(raw), strict=True):
                text = request[0]
                answer = probe.decode(text, row)
                if answer is None:
                    answer = {0: "profile", 10: "parse", 11: "bind"}[row[0][0]]
                    counts[answer] += 1
                else:
                    assert answer == probe.sub.oracle(text, row[1])
                    counts[answer[0]] += 1
                before, after = compare(tools, text.encode(), answer, digest)
                assert before[0] == 2 and (before == after or after[0] == 0)
    assert sum(counts.values()) == 29919 and counts["ok"] == 5793 and counts["E_TYPE"] == 4712
    print("edits", sum(counts.values()), dict(sorted(counts.items())), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (5, 7):
        raise SystemExit("use Python without -O, OLD_GCC OLD_CLANG NEW_GCC NEW_CLANG [KIT_GCC KIT_CLANG]")
    paths = [Path(p).resolve(strict=True) for p in sys.argv[1:]]
    files(paths[:4])
    if len(paths) == 6:
        edits(paths[:4], paths[4:])
