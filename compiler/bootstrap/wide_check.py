"""Audit wide conditions and small trees with distinct true-edge facts."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product, islice
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import host
import snapshot_ref
import snapshot_time
import snapshot_cli
import snapshot_host

BASE = "09e64ca1b6437ceb699412a3509a18be801ac46c"
HERE = Path(__file__).resolve().parent
MODES = (("--check",), ("--inspect",), ("--inspect", "--partial"),
         ("--emit-c",), ("--emit-c", "--opt-ir"))
CHILD = """
import sys, json, hashlib
import compiler01, ir01
for row in sys.stdin:
    source = json.loads(row)
    result = []
    for norm in (None, True, False):
        try:
            if norm is None:
                c = compiler01.Compiler(source)
                graphs = {}
            else:
                c, graphs = ir01.optimize(source, library=True, normalize=norm)
            reply = [c.build(True), c.info, getattr(c, 'trace', {}),
                     {k:g.dump() for k,g in graphs.items()}]
            result.append(hashlib.sha256(json.dumps(reply,sort_keys=True).encode()).hexdigest())
        except compiler01.Error as e:
            result.append([e.code,e.pos,e.message,e.related])
        except RecursionError:
            result.append("depth")
    print(json.dumps(result))
"""


def baseline(folder, revision=BASE):
    # Copy only compiler files from the tested original commit.
    git = ["git", "-C", HERE.parents[1]]
    names = sp.check_output([*git, "ls-tree", "-r", "--name-only", revision, "compiler"], text=True)
    for name in names.splitlines():
        p = Path(name).relative_to("compiler")
        if (str(p.parent) not in (".", "llvm_backend01") or p.name.startswith("test_")
                or p.suffix not in (".py", ".h")):
            continue
        dest = folder / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(sp.check_output([*git, "show", f"{revision}:{name}"]))


def shapes(terms):
    if len(terms) == 1:
        yield terms[0]
    else:
        for i in range(1, len(terms)):
            for left in shapes(terms[:i]):
                for right in shapes(terms[i:]):
                    yield f"({left} && {right})"


def mutations():
    for terms in product(("i<a.len", "a.len>i", "shrink(&mut a)", "a[i]>0",
                          "i<n", "a.len>0"), repeat=4):
        for cond in shapes(terms):
            yield f"""fn shrink(a:&mut Array<usize>)->bool{{
 a.truncate(0)
 return true
}}
fn f(i:usize,n:usize)->usize{{
 var a=Array<usize>()
 a.push(2)
 if {cond}{{return a[i]+1}}
 return 0
}}
"""


def batch(folder, docs):
    p = sp.run([sys.executable, "-S", "-c", CHILD], cwd=folder, text=True,
               env=dict(os.environ, PYTHONHASHSEED="0"), input=docs,
               capture_output=True, timeout=180)
    assert p.returncode == 0 and not p.stderr, p.stderr[-700:]
    return [json.loads(row) for row in p.stdout.splitlines()]


def graphs(root, group, docs, folders):
    counts, digest = Counter(), sha256()
    stream = iter(docs)
    while texts := list(islice(stream, 64)):
        rows = "".join(json.dumps(s) + "\n" for s in texts)
        answers = [batch(root / k, rows) for k in folders]
        for doc, *replies in zip(texts, *answers, strict=True):
            first = replies[0]
            assert all(x == first for x in replies), (group, doc[:250], replies)
            assert "depth" not in first
            counts["ok" if isinstance(first[0], str) else first[0][0]] += 1
            digest.update(json.dumps(first).encode())
    print(group, sum(counts.values()), dict(sorted(counts.items())), digest.hexdigest(), flush=True)
    return counts


def widths():
    for width in (1, 16, 128, 512, 1024, 4096):
        for kind in ("if", "while"):
            yield width, kind, snapshot_time.wide(width).replace("if let", kind + " let")


def errors():
    for width in (16, 512, 1024):
        source = snapshot_time.wide(width)
        for tag, term, code in (
            ("early", "first() && ", "E_UNKNOWN"),
            ("late", " && last()", "E_UNKNOWN"),
            ("shadow", " && let v0=a[wrong()]", "E_TYPE"),
            ("wrong", " && let x=a[q] && late()", "E_TYPE"),
            ("cycle", " && looped()", "E_CYCLE"),
            ("same", " && let extra=a[h]", "ok"),
        ):
            if tag == "early":
                doc = source.replace("if let", "if " + term + "let")
            else:
                doc = source.replace("{return v0", term + "{return v0")
            if tag == "cycle":
                doc += "fn looped()->bool{return looped()}\n"
            if tag == "same":
                doc += "fn v0()->bool{return true}\n"
            yield width, tag, doc, code


def check(root, corpus, focused):
    keys = ("before", "after", "guards", "snapshots")
    env = dict(os.environ, PYTHONHASHSEED="0")
    count, digest = Counter(), sha256()

    def compare(doc, name, modes, code=None, large=False):
        for key in keys:
            (root / key / "sample.nova").write_text(doc)
        for flags in modes:
            replies = {}
            for key in keys:
                if large and key == "before":
                    run = sp.run([sys.executable, "-S", "nova01.py", "--library", *flags,
                              "--diagnostics=json", "sample.nova"], cwd=root / key, env=env,
                              capture_output=True, timeout=60)
                    assert (run.returncode == 1 and not run.stdout
                            and b"maximum recursion depth" in run.stderr), (name, flags, run.stderr[:100])
                    count["depth"] += 1
                    continue
                reply = snapshot_cli.execute(root / key, flags, env)
                replies[key] = reply
                digest.update(snapshot_cli.signature(reply).encode())
            ref = replies["after"]
            assert all(x == ref for x in replies.values()), (name, flags, [v[0] for v in replies.values()])
            assert code is None or ref[0] == code, (name, flags, ref[3][:200])
            if code == "E_UNKNOWN" and "--partial" in flags:
                assert json.loads(ref[2])["unknown"]["f"]["reason"] == "missing"
            count[ref[0]] += 1
    if not focused:
        for name, doc in corpus:
            compare(doc, name, MODES)
        print("files", dict(sorted(count.items())), digest.hexdigest(), flush=True)
        count.clear()
    modes = (*MODES, ("--inspect", "--partial", "--focus", "f"))
    for width, kind, doc in widths():
        compare(doc, (width, kind), modes, "ok", width >= 512)
    print("widths", dict(sorted(count.items())), digest.hexdigest(), flush=True)
    count.clear()
    for width, tag, doc, code in errors():
        compare(doc, (width, tag), modes, code, width >= 512)
    print("errors", dict(sorted(count.items())), digest.hexdigest(), flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--graphs", action="store_true")
    opt.add_argument("--focused", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        baseline(root / "before")
        host.build(root / "after", None)
        files = list(snapshot_ref.files(BASE, 124))
        if args.graphs:
            assert not args.focused
            keys = ("before", "after")
            graphs(root, "files", (s for _, s in files), keys)
            assert graphs(root, "trees", mutations(), keys) == {"ok": 6480}
            graphs(root, "guards", snapshot_ref.matrix(), keys)
        else:
            import guard_host
            guard_host.build(root / "guards", "gcc")
            snapshot_host.build(root / "snapshots", "clang")
            check(root, files, args.focused)


if __name__ == "__main__":
    main()
