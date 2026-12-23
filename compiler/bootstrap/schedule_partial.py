"""Cross-check partial reports on every graph of up to three additional callers."""

from collections import Counter
import hashlib
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile


def child():
    from compiler01 import Compiler, Error
    from partial01 import recover, render

    for line in sys.stdin:
        s = json.loads(line)
        try:
            Compiler(s).build(True)
        except Error as e:
            assert (e.pos, e.code) == ("1:11", "E_UNKNOWN")
            data = recover(s, e)
            outputs = []
            if data is not None:
                for name in (None, "root", "a", "b", "c", "absent"):
                    outputs.append(render(data, name))
            print(
                json.dumps([e.code, e.pos, e.message, e.related, outputs]), flush=True
            )
        else:
            raise AssertionError("unknown call was accepted")


def graphs():
    for n in range(1, 4):
        keys = "abc"[:n]
        for bits in product((False, True), repeat=n * (n + 1)):
            graph = {}
            rows = ["fn root(){absent()}"]
            for i, k in enumerate(keys):
                group = bits[i * (n + 1) : (i + 1) * (n + 1)]
                edges = [
                    t
                    for t, enabled in zip([*keys, "root"], group, strict=True)
                    if enabled
                ]
                graph[k] = set(edges)
                rows.append(
                    "fn " + k + "(){" + "\n".join(t + "()" for t in edges) + "}"
                )
            yield "\n".join(rows), graph


def verify(s, graph, result):
    unknown = {"root"}
    while True:
        new = {k for k in graph if graph[k] & unknown} - unknown
        if not new:
            break
        unknown.update(new)
    known = graph.keys() - unknown
    todo = known.copy()
    while todo:
        sinks = {k for k in todo if graph[k].isdisjoint(todo)}
        if not sinks:
            assert not result, s
            return "withheld"
        todo -= sinks
    assert len(result) == 6
    full = json.loads(result[0])
    assert full["status"] == "unknown"
    assert full["sha256"] == hashlib.sha256(s.encode()).hexdigest()
    assert full["checked"].keys() == known and full["unknown"].keys() == unknown
    assert all(not x["unknown_effects"] for x in full["checked"].values())
    assert all(x["unknown_effects"] for x in full["unknown"].values())
    assert full["unknown"]["root"] == dict(
        unknown_effects=True, reason="missing", callee="absent", site="1:11"
    )
    for k, out in zip(("root", "a", "b", "c", "absent"), result[1:], strict=True):
        if k not in known | unknown:
            assert out is None
            continue
        data = json.loads(out)
        assert data["focus"] == k and data["sha256"] == full["sha256"]
        if k in known:
            assert data["checked"] == {k: full["checked"][k]} and not data["unknown"]
            continue
        route = {}
        while k != "root":
            assert k not in route
            route[k] = row = full["unknown"][k]
            assert row["reason"] == "dependency" and row["callee"] in graph[k]
            k = row["callee"]
        route["root"] = full["unknown"]["root"]
        assert not data["checked"] and data["unknown"] == route
    return "partial" if known else "all_unknown"


def run(root):
    import host
    import tree_host

    cases = list(graphs())
    requests = "".join(json.dumps(s) + "\n" for s, _ in cases)
    first = None
    for cc in ("python", "gcc", "clang"):
        folder = root / cc
        if cc == "python":
            host.build(folder, None)
        else:
            tree_host.build(folder, cc, schedule=True)
        shutil.copyfile(__file__, folder / "child.py")
        reply = sp.check_output(
            [sys.executable, "-S", "child.py", "--child"],
            input=requests.encode(),
            cwd=folder,
            timeout=240,
        )
        assert first is None or first == reply
        first = reply
        count = Counter()
        for (s, g), line in zip(cases, reply.splitlines(), strict=True):
            count[verify(s, g, json.loads(line)[-1])] += 1
        print(
            cc, len(cases), dict(count), hashlib.sha256(reply).hexdigest(), flush=True
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    if sys.argv[1:] == ["--child"]:
        child()
    else:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work))
