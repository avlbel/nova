"""Charge the optional alignment, including its extra argument and the diff control."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import shlex

from control import control, restore
from corpus import requests
from price import HERE, price
from history import BASE, _git
from present import drafts
from reader import encode, decode, tokens


def verify_control():
    lines = b"".join(f"row {i}\n".encode() for i in range(32))
    cases = [b"", b"\n", b"a", b"a\r", b"a\r\n", b"a\n", b"a\n\n",
             b"@@\n---\n+++\n", b"\\ No newline at end of file\n",
             "вход\n".encode(), lines, b"start\n"+lines+b"end"]
    for a in cases:
        for b in cases:
            control([("old/p", a), ("new/p", b)])
    delta = b"--- a\n+++ b\n@@ -1 +1 @@\n-x\n+y\n"
    for wrong in (delta[:-1], delta.replace(b"-x", b"-q"), delta.replace(b"+1", b"+3"),
                  delta.replace(b"-1", b"-1,2")):
        try:
            restore(b"x\n", wrong, "a", "b")
        except ValueError:
            continue
        raise AssertionError("invalid diff accepted")
    print("control", len(cases)**2, "pairs, 4 malformed")


def compare(previous, files):
    paths = [path for path, _ in files]
    assert json.loads(previous["paths"]) == paths
    assert previous["blobs"] == " ".join(sha256(b).hexdigest() for _, b in files)
    row = {k:previous[k] for k in ("episode", "base", "paths", "blobs")}
    (cat, original), (diff, delta) = control(files)
    row.update(old_cmd=tokens(cat), old_reply=tokens(original.decode()),
               diff_cmd=tokens(diff), diff_reply=tokens(delta.decode()),
               diff_hash=sha256(delta).hexdigest())
    row["both"] = int(previous["cat_cmd"])+int(previous["cat_reply"])
    row["unified"] = sum(row[k] for k in ("old_cmd", "old_reply", "diff_cmd", "diff_reply"))
    command = ["python3", "-B", "compiler/trials/readpacks/reader.py"]
    for name in ("bytes", "align", "tokens"):
        flags = ["--tokens" if name == "tokens" else "--bytes"]
        if name != "bytes":
            flags.append("--align")
        wire = encode(files, tokens if name=="tokens" else None, align=name!="bytes")
        assert decode(wire) == files
        row[name+"_bytes"] = len(wire)
        row[name+"_hash"] = sha256(wire).hexdigest()
        row[name+"_cmd"] = tokens(shlex.join([*command, *flags, "--", *paths]))
        row[name+"_reply"] = tokens(wire.decode())
        row[name] = row[name+"_cmd"]+row[name+"_reply"]
    for k in ("bytes_bytes", "bytes_hash", "bytes_cmd", "bytes_reply"):
        assert str(row[k]) == str(previous[k])
    assert row["align_bytes"] <= row["bytes_bytes"]
    assert row["tokens_reply"] <= int(previous["tokens_reply"])
    return row


def transfer():
    """Earlier system-language snapshots and single-site repairs. No graph sources."""
    log = _git("log", "--first-parent", "--diff-merges=first-parent", "--diff-filter=M",
               "--no-renames", "--name-only", "--format=:%H", BASE, "--",
               ":(top,glob)compiler/**/*.nova")
    for line in log.decode().splitlines():
        if line.startswith(":"):
            commit = line[1:]
        elif line:
            assert line.startswith("compiler/") and line.endswith(".nova")
            yield "early", commit, [("old/"+line, _git("show", commit+"^1:"+line)),
                                    ("new/"+line, _git("show", commit+":"+line))]
    prior = HERE.parent/"borrowlines"/"programs.json"
    seen = set()
    for task, programs in json.loads(prior.read_text()).items():
        originals = drafts.complete(task, drafts.blocks(task))
        for index, package in enumerate(programs):
            for i, (a, b) in enumerate(zip(originals, package, strict=True)):
                if a == b or (a, b) in seen:
                    continue
                seen.add((a, b))
                path = f"/{task}{i}.nova"
                yield "local", task+str(index), [("old"+path, a.encode()), ("new"+path, b.encode())]


def report(rows):
    print("pairs", len(rows), "changed", sum(r["bytes_hash"] != r["align_hash"] for r in rows),
          "reply grew", sum(r["bytes_reply"] < r["align_reply"] for r in rows))
    for k in ("both", "unified", "bytes", "align", "tokens"):
        total = sum(r[k] for r in rows)
        smaller = sum(r["align"] < r[k] for r in rows)
        larger = sum(r["align"] > r[k] for r in rows)
        print(k, total, "savings of align %", round(100*(1-sum(r["align"] for r in rows)/total), 3),
              "cheaper", smaller, "dearer", larger)
    print("extra flag", sum(r["align_cmd"]-r["bytes_cmd"] for r in rows))
    print("tokenizer changed", sum(r["tokens_hash"] != r["align_hash"] for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    verify_control()
    with (HERE/"reads.csv").open(newline="") as f:
        previous = [r for r in csv.DictReader(f) if r["sample"]=="versions"]
    pairs = [(episode, base, files) for name, episode, base, files in requests()
             if name == "versions"]
    rows = []
    for old, (episode, base, files) in zip(previous, pairs, strict=True):
        assert (old["episode"],old["base"]) == (episode,base)
        rows.append(compare(old, files))
    assert len(rows) == 54
    primary = rows.copy()
    extra = {"early":[], "local":[]}
    for label, revision, files in transfer():
        old = price(label, revision, label, files)
        extra[label].append(compare(old, files))
        rows.append(extra[label][-1])
    assert len(extra["early"]) == 3 and extra["local"]
    buf = io.StringIO()
    table = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    table.writeheader()
    table.writerows(rows)
    data = buf.getvalue().encode()
    if args.new:
        with args.new.open("xb") as f:
            f.write(data)
    else:
        assert data == (HERE/"aligned.csv").read_bytes()
    report(primary)
    report([r for r in primary if not r["episode"].startswith("5944e5b4")])
    prominent = {"emit.nova", "scalar.nova", "locals.nova"}
    report([r for r in primary if Path(json.loads(r["paths"])[0]).name not in prominent])
    for label, subset in extra.items():
        print(label)
        report(subset)
