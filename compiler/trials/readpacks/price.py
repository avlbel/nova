"""Price whole responses and shell commands, separately. No compiler calls."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import shlex

from corpus import requests
from reader import encode, decode, plain, tokens

HERE = Path(__file__).resolve().parent
MODES = ("plain", "bytes", "tokens")


def price(label, episode, parent, files):
    paths = [name for name, _ in files]
    row = dict(sample=label, episode=episode, base=parent, files=len(paths),
               paths=json.dumps(paths, ensure_ascii=False),
               blobs=" ".join(sha256(data).hexdigest() for _, data in files))
    command = ["python3", "-B", "compiler/trials/readpacks/reader.py"]
    row["bare"] = tokens(shlex.join([*command, "--", *paths]))
    row["cat_cmd"] = sum(tokens(shlex.join(["cat", "--", path])) for path in paths)
    row["cat_reply"] = sum(tokens(body.decode()) for _, body in files)
    out = [plain(files), encode(files), encode(files, count=tokens)]
    assert out[2] in out[:2]
    for mode, wire in zip(MODES, out, strict=True):
        assert decode(wire) == files
        row[mode+"_hash"] = sha256(wire).hexdigest()
        row[mode+"_bytes"] = len(wire)
        row[mode+"_reply"] = tokens(wire.decode())
        row[mode+"_cmd"] = tokens(shlex.join([*command, "--"+mode, "--", *paths]))
    assert row["bytes_bytes"] <= row["plain_bytes"]
    assert row["tokens_reply"] <= row["plain_reply"]
    return row


def totals(name, rows):
    if not rows:
        return
    print(name, "reads", len(rows), "files", sum(r["files"] for r in rows),
          "single", sum(r["files"] == 1 for r in rows),
          "episodes", len(set(r["episode"] for r in rows)))
    cat = sum(r["cat_cmd"] + r["cat_reply"] for r in rows)
    print("  cat sum", cat)
    bare = sum(r["bare"] for r in rows)
    for mode in MODES:
        changed = sum(r[mode+"_hash"] != r["plain_hash"] for r in rows)
        growth = sum(r[mode+"_reply"] > r["plain_reply"] for r in rows)
        smaller = sum(r[mode+"_reply"] < r["plain_reply"] for r in rows)
        reply = sum(r[mode+"_reply"] for r in rows)
        cmd = sum(r[mode+"_cmd"] for r in rows)
        lengths = sum(r[mode+"_bytes"] for r in rows)
        if mode == "plain":
            ref, ref_bare = cmd+reply, bare+reply
        print(" ", mode, "grouped", changed, "cheaper", smaller, "dearer", growth,
              "bytes", lengths, "reply", reply, "args", cmd, "sum", cmd+reply,
              "saved %", round(100*(1-(cmd+reply)/ref), 3),
              "vs cat %", round(100*(1-(cmd+reply)/cat), 3),
              "vs bare %", round(100*(1-((cmd if mode=="tokens" else bare)+reply)/ref_bare), 3))


def report(rows):
    for sample in ("E", "R", "directory", "before", "after", "versions"):
        group = [r for r in rows if r["sample"] == sample]
        totals(sample, group)
        if sample not in ("before", "after", "versions"):
            continue
        episode = Counter()
        unique = {}
        for r in group:
            episode[r["episode"]] += r["plain_reply"]+r["plain_cmd"]
            unique.setdefault(r["blobs"], r)
        largest = episode.most_common(1)[0][0]
        totals(sample+" multiple", [r for r in group if r["files"] > 1])
        totals(sample+" unique", list(unique.values()))
        totals(sample+" without "+largest, [r for r in group if r["episode"] != largest])
    for label in ("before","after"):
        seen = {r["episode"] for r in rows if r["sample"] == label}
        other = {r["episode"] for r in rows if r["sample"] in ("before","after")}
        print(label, "no files", len(other-seen), "of", len(other))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    rows = [price(*request) for request in requests()]
    buf = io.StringIO()
    table = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    table.writeheader()
    table.writerows(rows)
    raw = buf.getvalue().encode()
    if args.new:
        with args.new.open("xb") as f:
            f.write(raw)
    else:
        assert raw == (HERE/"reads.csv").read_bytes()
    report(rows)
