"""Price visible commands and replies for a single update to a retained text."""
from argparse import ArgumentParser
import csv
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path
from shlex import join

import rcs_price
import seen
from reader import tokens
from rcs_packet import NOTE


HERE = Path(__file__).resolve().parent
CLI = ["python3", "-B", "compiler/trials/readpacks/seen.py"]
GROUPS = {"versions":54,"no_merge":50,"no_large":13,"early":3,"local":81,"edit":8}


def stale(data):
    for i, v in enumerate(data):
        if v < 128:
            return data[:i] + (b"x" if v != 120 else b"y") + data[i+1:]
    raise ValueError("the measured files must have an ASCII byte")


def sample(pair, previous):
    group, episode, base, files, _ = pair
    (left, a), (right, b) = files
    row = dict(sample=group, episode=episode, base=base, paths=json.dumps([left,right]),
               blobs=seen.digest(a)+" "+seen.digest(b))
    assert all(previous[k]==v for k,v in row.items())
    delta = rcs_price.diff(a,b)
    assert seen.digest(delta)==previous["diff_hash"]
    first = seen.snapshot(a)
    fingerprint = first.partition(b"\n")[0].split()[2].decode()
    assert fingerprint==seen.digest(a) and seen.decode(first)==a
    hit = seen.reply(fingerprint,a,b)
    changed = stale(a)
    assert len(changed)==len(a) and a!=changed
    miss = seen.reply(fingerprint,changed,b)
    assert seen.decode(hit,a,fingerprint)==seen.decode(miss,a,fingerprint)==b
    assert miss.startswith(b"STALE ") and miss.partition(b"\n")[2]==b
    # Rebuild the alternatives from the independent historical diff.
    head = f"{len(b)} {seen.digest(b)}\n".encode()
    full = b"FULL "+head+b
    patch = b"RCS "+head+NOTE+delta
    assert hit == min((full,patch),key=len)
    row["form"] = hit.split(b" ",1)[0].decode()
    row["stale_blob"] = seen.digest(changed)

    def cost(name, args, data):
        question = tokens(join(args))
        answer = tokens(data.decode())
        row[name+"_cmd"] = question
        row[name+"_reply"] = answer
        row[name+"_bytes"] = len(data)
        row[name+"_hash"] = seen.digest(data)
        return question+answer

    old = cost("old", ["cat","--",left],a)
    row["cat"] = cost("new", ["cat","--",right],b)
    row["diff"] = cost("diff", ["diff","-n","--",left,right],delta)
    assert old+row["cat"]==int(previous["cat"]) and old+row["diff"]==int(previous["external"])
    row["extra"] = cost("snapshot",[*CLI,"--snapshot","--",left],first)-old
    cmd = [*CLI,"--seen",fingerprint,"--",left,right]
    row["hit"] = row["extra"]+cost("match",cmd,hit)
    row["miss"] = row["extra"]+cost("stale",cmd,miss)
    return row


def groups(rows):
    for key,n in GROUPS.items():
        subset = [r for r in rows if r["sample"]==key]
        if key in ("no_merge","no_large"):
            subset = [r for r in rows if r["sample"]=="versions"]
            if key=="no_merge":
                subset = [r for r in subset if not r["episode"].startswith("5944e5b4")]
            else:
                large = {"emit.nova","scalar.nova","locals.nova"}
                subset = [r for r in subset if Path(json.loads(r["paths"])[0]).name not in large]
        assert len(subset)==n
        yield key,subset


def report(rows):
    print("sample N cat_new hit miss worst10 uniform10 snapshot_extra external meets_5pct")
    for group, part in groups(rows):
        n = len(part)
        cat, hit, miss, extra, diff = (sum(r[k] for r in part) for k in ("cat","hit","miss","extra","diff"))
        tenth = Fraction(n,10)
        penalty = sorted((r["miss"]-r["hit"] for r in part),reverse=True)
        worst = hit+sum(p*min(1,max(0,tenth-i)) for i,p in enumerate(penalty))
        fees = [hit+(miss-hit)*Fraction(i,100) for i in (0,10,25,50,100)]
        gate = Fraction(cat*95,100)
        assert miss>hit
        limit = (gate-hit)/(miss-hit)
        threshold = "none" if limit<0 else f"{100*min(1,float(limit)):.4f}%"
        passed = max(worst,fees[0],fees[1])<=gate
        selected = sum(r["form"]=="RCS" for r in part)
        wins = sum(r["hit"]<r["cat"] for r in part)
        print(group,n,cat,hit,miss,f"{float(worst):.1f}",f"{float(fees[1]):.1f}",extra,diff,passed)
        print("  delta",selected,"wins",wins,"already paid",hit-extra,miss-extra,
              "saving threshold",threshold,"uniform"," ".join(f"{float(x):.2f}" for x in fees))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--new",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with (rcs_price.HERE/"rcs_prices.csv").open(newline="") as stream:
        rows = [sample(pair,prev) for pair,prev in zip(rcs_price.pairs(),csv.DictReader(stream),strict=True)]
    assert len(rows)==146
    report(rows)
    out = StringIO()
    writer = csv.DictWriter(out,fieldnames=rows[0],lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    result = out.getvalue().encode()
    if args.new:
        with args.new.open("xb") as stream:
            stream.write(result)
    else:
        assert result==(HERE/"seen_prices.csv").read_bytes()


if __name__=="__main__":
    main()
