"""Private retry after a stale submission. Count one refresh, not a whole agent session."""
from argparse import ArgumentParser
import csv
from hashlib import sha256
import io
from pathlib import Path
import re
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parents[2]
sys.path[:0] = [str(COMPILER), str(HERE.parent)]
from compiler01 import Compiler
from retry_client import RetryClient as Client
from snapshot_client import Document, FULL, rcs
from reader import tokens

FILES = {"wallet": ("edit/solutions/nova1/wallet.nova", 185, 215),
         "queue": ("queue/solutions/nova2/queue.nova", 26, 46)}
RETRY = "запись отклонена, прочитайте цель заново"
CONTROLS = ("same", "return")
CHANGES = ("near", "far", "overlap", "insert", "delete", "two", "rename", "indent")
MODES = ("full", "keep", "diff", "zero", "lines")


def once(src, before, after):
    assert src.count(before) == 1, before
    return src.replace(before, after)


def change(task, kind, src, *, revised=False):
    if kind in CONTROLS:
        return src
    if kind == "two":
        return change(task, "near", change(task, "far", src))
    if kind == "indent":
        return re.sub(rb"(?m)^(?:    )+", lambda m: b"  " * (len(m[0]) // 4), src)
    if task == "wallet":
        overlap = b"let lifetime: usize = " if revised else b"s.remaining = "
        pairs = {
            "near": (b"return reject(old, 11)", b"return reject(old, 21)"),
            "far": (b"daily: 500", b"daily: 550"),
            "overlap": (overlap + b"3\n", overlap + b"5\n"),
            "insert": (b"fn reserve(", "// Резерв\nfn reserve(".encode()),
            "delete": (b"\n\nfn reserve(", b"\nfn reserve("),
        }
        names = b"longest", b"best_streak"
    else:
        pairs = {
            "near": (b"let op = r % 8", b"let op = (r / 2) % 8"),
            "far": (b"hash * 65537", b"hash * 65539"),
            "overlap": (b"r / 8", b"r / 16"),
            "insert": (b"    var r = seed", "    // Начало\n    var r = seed".encode()),
            "delete": (b"                saved[b] = 0\n", b""),
        }
        names = b"bookmarks", b"marks"
    if kind == "rename":
        assert src.count(names[0]) > 1
        return src.replace(*names)
    return once(src, *pairs[kind])


def revise(task, src):
    # The rewrite sees only this version. Never pass it the foreign edit.
    if task == "wallet":
        rules = [(rb"s\.remaining = (3|5)", rb"let lifetime: usize = \2\n\1s.remaining = lifetime"),
                 (rb"s\.ticket = 0", rb"let cleared: usize = 0\n\1s.ticket = cleared")]
    else:
        rules = [(rb"let a = r / (8|16) % width", rb"let lane_a = r / \2\n\1let a = lane_a % width"),
                 (rb"let b = r / 65536 % width", rb"let lane_b = r / 65536\n\1let b = lane_b % width")]
    for old, new in rules:
        src, count = re.subn(rb"(?m)^([ \t]+)" + old + rb"$", rb"\1" + new, src)
        assert count == 1
    return src


def golden(task, source):
    # Expected draft is constructed separately from the line matcher.
    if task == "wallet":
        src = once(source, b"s.remaining = 3", b"let lifetime: usize = 3\n    s.remaining = lifetime")
        return once(src, b"s.ticket = 0", b"let cleared: usize = 0\n    s.ticket = cleared")
    src = once(source, b"let a = r / 8 % width", b"let lane_a = r / 8\n        let a = lane_a % width")
    return once(src, b"let b = r / 65536 % width", b"let lane_b = r / 65536\n        let b = lane_b % width")


def unified(base, target, flag):
    if base == target:
        return b"SAME\n"
    with TemporaryDirectory() as work:
        path = Path(work) / "base"
        path.write_bytes(base)
        (Path(work) / "next").write_bytes(target)
        diff = sp.run(["diff", "-a", flag, "--label", "base", "--label", "next", "--", "base", "next"],
                      cwd=work, capture_output=True, timeout=5, env={"LC_ALL": "C"})
        assert diff.returncode == 1 and not diff.stderr and diff.stdout.startswith(b"--- base\n+++ next\n")
        # Only the generated local diff is applied, always to our throwaway copy.
        sp.run(["patch", "--silent", "--batch", "--fuzz=0", "base"], cwd=work, input=diff.stdout,
               check=True, capture_output=True, timeout=5, env={"LC_ALL": "C"})
        assert path.read_bytes() == target
        return diff.stdout if len(diff.stdout) < len(FULL + target) else FULL + target


def refresh(task, kind, base, target, draft, wanted, mode):
    key = task, kind
    doc = Document(base)
    client = Client()
    assert client.update(key, doc) == FULL + base
    assert client.stage(key, doc, lambda data: revise(task, data)) == draft
    if kind == "return":
        doc.publish(change(task, "far", base))
    doc.publish(target)
    assert not client.commit(key, doc, keep_on_conflict=mode != "full")
    retained = client.retained()
    assert retained == (0 if mode == "full" else len(base))
    assert not client.commit(key, doc)
    try:
        client.stage(key, doc, lambda text: draft)
    except ValueError:
        pass
    else:
        raise AssertionError("the stale snapshot cannot be edited")
    assert doc.read().data == target
    cmd = "update"
    if mode == "lines":
        # Price only the visible interval. A partial response cannot authorize
        # a whole-document rewrite in this experiment.
        _, lo, hi = FILES[task]
        old, new = base.splitlines(True), target.splitlines(True)
        reply = b"".join(new[lo-1:hi])
        assert revise(task, b"".join(old[lo-1:hi])) != b"".join(old[lo-1:hi])
        exact = b"".join(old[:lo-1]) + reply + b"".join(old[hi:]) == target
        visible = reply != b"".join(old[lo-1:hi])
        return f"lines {lo} {hi}", reply, retained, exact, visible
    if mode in ("full", "keep"):
        reply = client.update(key, doc)
        if reply.startswith(FULL):
            assert reply == FULL + target
        else:
            assert mode == "keep" and reply.startswith(rcs.NOTE)
            assert rcs._restore(base, reply[len(rcs.NOTE):], len(target)) == target
    else:
        # The delta is verified against the same issued base. The live client
        # normally uses RCS. Substitute the alternative encoder only in this trial.
        from unittest.mock import patch
        flag = "-u" if mode == "diff" else "-U0"
        with patch("snapshot_client.render", side_effect=lambda a, b: unified(a, b, flag)) as render:
            reply = client.update(key, doc)
            render.assert_called_once_with(base, target)
    assert not client.commit(key, doc) and doc.read().data == target
    assert client.stage(key, doc, lambda data: revise(task, data)) == wanted
    assert client.commit(key, doc, keep_on_conflict=True)
    assert client.retained() == 0 and doc.read().data == wanted
    return cmd, reply, retained, True, base != target

def digest(data):
    return sha256(data).hexdigest()


def generate():
    for task, (filename, _, _) in FILES.items():
        base = (COMPILER / filename).read_bytes()
        draft = golden(task, base)
        seen = set()
        for kind in (*CONTROLS, *CHANGES):
            target = change(task, kind, base)
            wanted = change(task, kind, draft, revised=True)
            assert (target == base) == (kind in CONTROLS) == (draft == wanted)
            for raw in (target, wanted):
                if raw not in seen:
                    assert Compiler(raw.decode()).build(library=True)
                    seen.add(raw)
            for mode in MODES:
                cmd, reply, retained, exact, visible = refresh(task, kind, base, target, draft, wanted, mode)
                fmt = ("lines" if mode == "lines" else "full" if reply.startswith(FULL)
                       else "same" if reply == b"SAME\n" else "rcs" if reply.startswith(rcs.NOTE) else mode)
                yield dict(task=task, kind=kind, mode=mode, form=fmt, exact=int(exact), visible=int(visible),
                           retained=retained, refusal=tokens(RETRY), command=tokens(cmd),
                           response=tokens(reply.decode()), size=len(reply), reply=digest(reply),
                           base=digest(base), target=digest(target), draft=digest(draft), wanted=digest(wanted))
        assert len(seen) == 18


def report(rows):
    for task in FILES:
        for name, changes in (("edits", CHANGES), ("controls", CONTROLS)):
            totals = {}
            print(task, name, "mode responses refusal command total saving_pct exact visible full retained")
            for mode in MODES:
                group = [r for r in rows if r["task"] == task and r["kind"] in changes and r["mode"] == mode]
                assert len(group) == len(changes)
                costs = [sum(r[k] for r in group) for k in ("response", "refusal", "command")]
                totals[mode] = sum(costs)
                print(mode, *costs, sum(costs), f"{100*(1-sum(costs)/totals['full']):.2f}" if mode != "lines" else "-",
                      sum(r["exact"] for r in group), sum(r["visible"] for r in group),
                      sum(r["form"] == "full" for r in group), max(r["retained"] for r in group))
            if name == "edits":
                print(task, "versus full", "pass" if totals["keep"] * 5 <= totals["full"] * 4 else "hold")
                for kind in changes:
                    group = {r["mode"]: r for r in rows if r["task"] == task and r["kind"] == kind}
                    print(task, kind, *(group[m]["response"] for m in MODES),
                          "lines", group["lines"]["exact"], group["lines"]["visible"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--new", type=Path, help="write a new CSV instead of checking the archive")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    rows = list(generate())
    assert len(rows) == 100
    with io.StringIO(newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        data = stream.getvalue().encode()
    if args.new:
        with args.new.open("xb") as out:
            out.write(data)
    else:
        assert data == (HERE / "retry.csv").read_bytes()
    report(rows)
