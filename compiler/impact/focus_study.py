"""Token accounting for requests for one function, without an agent or model."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import partial01  # noqa: E402

COMMAND = (
    "python3 -S nova01.py sample.nova --library --inspect --partial --diagnostics=json"
)
KIND = ("independent", "fan", "chain", "tree")
ARCHIVE = Path(__file__).with_name("focus.csv")


def parent(kind, i):
    if i == 0 or kind == "independent":
        return None
    return {"fan": 0, "chain": i - 1, "tree": (i - 1) // 2}[kind]


def program(kind, n, error):
    text = ""
    for i in range(n):
        p = parent(kind, i)
        rhs = "n" if p is None else f"node{p}(n)"
        if i == 0 and error:
            rhs = "unresolved(n)"
        text += f"fn node{i}(n: usize) -> usize {{ return {rhs} }}\n"
    return text


def validate(kind, i, error, full, subset):
    name = f"node{i}"
    assert subset["focus"] == name
    assert subset["sha256"] == full["sha256"]
    assert subset["status"] == full["status"] == ("unknown" if error else "complete")
    if not error or (kind == "independent" and i):
        assert subset["checked"] == {name: full["checked"][name]}
        assert not subset["unknown"]
    else:
        assert not subset["checked"]
        expected = {}
        while True:
            p = parent(kind, i)
            target = "unresolved" if p is None else f"node{p}"
            expected[f"node{i}"] = dict(
                callee=target,
                unknown_effects=True,
                reason="missing" if p is None else "dependency",
                site=f"{i + 1}:{len(f'fn node{i}(n: usize) -> usize {{ return ') + 1}",
            )
            if p is None:
                break
            i = p
        assert subset["unknown"] == expected
        assert all(full["unknown"][k] == v for k, v in expected.items())


def measure(tmp, cli):
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")
    print("tiktoken", tiktoken.__version__, enc.name)

    def cost(text):
        return len(enc.encode_ordinary(text))

    def compact(data):
        return json.dumps(data, separators=(",", ":")) + "\n"

    def run(*extra):
        cmd = [sys.executable, "-S", ROOT / "nova01.py", *COMMAND.split()[3:], *extra]
        p = sp.run(
            cmd, cwd=tmp, capture_output=True, text=True, timeout=20, env={"PATH": ""}
        )
        assert p.returncode in (0, 1) and "Traceback" not in p.stderr, p
        return p.returncode, p.stdout, p.stderr

    for n in (8, 32, 128):
        for kind in KIND:
            for error in (0, 1):
                source = program(kind, n, error)
                (tmp / "sample.nova").write_text(source)
                rc, stdout, stderr = run()
                assert rc == error
                full = json.loads(stdout)
                assert full["sha256"] == sha256(source.encode()).hexdigest()
                for i in (0, n // 2, n - 1):
                    name = f"node{i}"
                    point = partial01.focus(full, name)
                    validate(kind, i, error, full, point)
                    answer = compact(point)
                    if cli:
                        assert (rc, answer, stderr) == run("--focus", name)
                    yield dict(
                        n=n,
                        kind=kind,
                        error=error,
                        index=i,
                        sha256=full["sha256"],
                        answer=sha256(answer.encode()).hexdigest(),
                        read=cost("cat sample.nova"),
                        source=cost(source),
                        command=cost(COMMAND),
                        full=cost(stdout),
                        packed=cost(compact(full)),
                        request=cost(COMMAND + " --focus " + name),
                        reply=cost(answer),
                        diagnostic=cost(stderr),
                    )


def summary(rows):
    assert len(rows) == 72
    for ns in ((8,), (32,), (128,), (32, 128)):
        sample = [r for r in rows if int(r["n"]) in ns]
        scores = []
        read = 0
        triple = {}
        for r in sample:
            d = {
                k: int(r[k])
                for k in (
                    "request",
                    "reply",
                    "diagnostic",
                    "command",
                    "packed",
                    "full",
                    "source",
                    "read",
                )
            }
            focus = d["request"] + d["reply"] + d["diagnostic"]
            total = d["command"] + d["packed"] + d["diagnostic"]
            scores.append(focus / total)
            read += focus < d["source"] + d["read"]
            triple[r["sha256"]] = triple.get(r["sha256"], 0) + focus
        wins = sum(
            triple[r["sha256"]]
            < int(r["command"]) + int(r["packed"]) + int(r["diagnostic"])
            for r in sample
            if r["index"] == "0"
        )
        print(
            ns,
            len(scores),
            median(scores),
            max(scores),
            "cheaper",
            read,
            "three",
            wins,
            len(triple),
        )
    print("passed", median(scores) <= 0.35 and max(scores) <= 1.10 and read >= 36)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--new", type=Path)
    group.add_argument("--match", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.new and args.new.exists():
        parser.error("keep assertions, use a fresh path")
    path = args.new or ARCHIVE
    if args.new or args.match:
        with tempfile.TemporaryDirectory() as work:
            fresh = list(measure(Path(work), args.match))
        if args.new:
            with path.open("x", newline="") as out:
                w = csv.DictWriter(out, fieldnames=fresh[0], lineterminator="\n")
                w.writeheader()
                w.writerows(fresh)
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    if args.new or args.match:
        assert rows == [{k: str(v) for k, v in r.items()} for r in fresh]
    summary(rows)
