"""Price a private B4 diagnostic with preassigned larger groups on short inputs."""
from argparse import ArgumentParser
import csv
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

import array_cost
from dual_cases import cases, B, L
from dual_check import DATA, dumps, matrices, validate_move
from dual_order import python_error
import loan_cost as prior
from loan_cost import HERE, TAGS, FIELDS, FLAG, display, stamp
from loan_kits import ORDER
from loan_order_oracle import message
from receiver_path_cost import historical, measure, verify

BASE = "4ef32d7725b6cb5d199498eccabefdb38760f0ca"
SEEDS = {"first":29101, "repeat":29102}
SINGLE = ("write", "length", "index", "later", "limit", "tail")
BATCHES = {"errors":SINGLE[1:], "mixed":(*SINGLE, "write")}
CASES = [*prior.CASES, *product(("check","emit"), SINGLE),
         *(("check-series", name) for name in BATCHES)]
assert len(CASES) == len(set(CASES)) == 27 and len(TAGS) == 4


def extra():
    """Use archived byte-exact expectations and one new, late statement."""
    keys = [("mini","x[0]=0"), ("mini",B), ("counter",f"x[{L}]=t(&mut x,x[1])"),
            ("edge","good_late"), ("limits","lhs256-conflict")]
    records = (DATA/"positions.jsonl").read_bytes().splitlines()
    items = {}
    for (group, label, raw, _), line in zip(cases(), records):
        if (group, label) not in keys:
            continue
        i = keys.index((group,label))
        _, g, k, sha, left, err, pos, right = json.loads(line)
        assert (g, k, sha) == (group, label, stamp(raw)[1])
        a, b = [(dumps(v)+"\n").encode() for v in (left,right)]
        if i in (0, 3):
            assert a == b and (a == b"0\n") == (i == 0)
        else:
            validate_move(raw, a, b, (err,pos))
        items[SINGLE[i]] = raw, a, b
    raw = items["length"][0].replace(B.encode(), b"x.push(0)\n"*3072+B.encode())
    src = raw.decode()
    left = message(src, src.index("&mut x,0"))
    right = message(src, src.index("x.len"))
    validate_move(raw, left, right, python_error(raw))
    items["tail"] = raw, left, right
    assert set(items) == set(SINGLE)
    assert [name for name,(raw,_,_) in items.items() if len(raw) > 1024] == ["tail"]
    return items


def rounds(name):
    return 512 if name in (*SINGLE[:-1], *BATCHES) else 128


def schedule(seed):
    rng = Random(seed)
    blocks = [[] for _ in range(512)]
    for (cmd, name), tag, pair in product(CASES, TAGS, ("candidate","control")):
        orders = ["AB","BA"] * (rounds(name)//2)
        rng.shuffle(orders)
        for block, order in zip(blocks, orders):
            block.append((cmd, name, tag, pair, order))
    for i, block in enumerate(blocks):
        rng.shuffle(block)
        for key in block:
            yield i, *key


def identity(revision):
    assert len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
    sp.run(["git","merge-base","--is-ancestor",BASE,revision], cwd=HERE, check=True)
    tree = sp.check_output(["git","rev-parse",revision+":compiler"], text=True, cwd=HERE).strip()
    inputs, good = prior.references()
    refs = {}
    for side, matrix in zip("AB", matrices(DATA)[:2], strict=True):
        for tag in TAGS:
            entry = matrix["B"][tag]["e0c0p0"]
            refs.setdefault(tag,{})[side] = {k:entry[k][1] for k in (*ORDER,"SHA256SUMS")}
    items = extra()
    for name,(raw,_,_) in items.items():
        inputs[name] = stamp(raw)
    messages = {name:[stamp(a),stamp(b)] for name,(_,a,b) in items.items()}
    codes = json.loads((DATA/"outputs.json").read_bytes())
    [index] = [i for i,(_,_,raw,_) in enumerate(cases()) if raw == items["write"][0]]
    return dict(base=BASE, revision=revision, compiler_tree=tree, inputs=inputs, accepted=good,
                messages=messages, write=codes[str(index)], builds=refs)


def prepare(root, kits, refs):
    paths = historical(root, refs["inputs"])
    items = extra()
    for name,(raw,_,_) in items.items():
        path = root/name
        path.write_bytes(raw)
        paths["check", name] = path, ()
        paths["emit", name] = path, (FLAG,)
    for name, names in BATCHES.items():
        paths["check-series", name] = Path("/dev/null"), [root/n for n in names]
    assert set(paths) == set(CASES)
    replies = {}
    for (cmd,name), tag, side in product(CASES, TAGS, "AB"):
        src, args = paths[cmd,name]
        with src.open("rb") as stream:
            p = sp.run([kits[tag,side]/cmd, *args], stdin=stream, capture_output=True, timeout=30)
        reply = p.returncode, p.stdout, p.stderr
        if (cmd,name) in prior.CASES:
            label = " ".join((tag.split("-")[0], cmd, name))
            assert (p.returncode, p.stderr, stamp(p.stdout)) == (0,b"",refs["accepted"][label])
            assert replies.setdefault(label,reply) == reply
        elif name == "write":
            output = stamp(b"") if cmd == "check" else refs["write"]
            assert (p.returncode,p.stderr,stamp(p.stdout)) == (0,b"",output)
            assert replies.setdefault((cmd,name),reply) == reply
        else:
            index = 1 if side == "A" else 2
            if name in BATCHES:
                assert reply == (0,b"".join(items[key][index] for key in BATCHES[name]),b"")
            else:
                assert reply == (2,b"",items[name][index]), (tag,cmd,name,side,reply)
        replies[cmd,name,tag,side] = reply
    return paths, replies


def collect(folder, roots, seed):
    rev = prior.clean()
    refs = identity(rev)
    kits = verify(roots, refs["builds"])
    meta = prior.environment()
    assert meta["cpu"] == [0]
    meta.update(seed=seed, artifacts=refs)
    folder.mkdir()
    raw = folder/"raw.csv"
    record = folder/"manifest.json"
    with TemporaryDirectory() as work:
        root = Path(work)
        sp.run(["gcc","-std=c11","-O2","driver_meter.c","-o",root/"meter"], cwd=HERE, check=True)
        meta["meter"] = stamp((root/"meter").read_bytes())
        paths, replies = prepare(root,kits,refs)
        record.write_text(json.dumps(meta,indent=1)+"\n")
        with raw.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(FIELDS)
            for key in schedule(seed):
                writer.writerow(measure(root,kits,paths,replies,key))
        assert meta["meter"] == stamp((root/"meter").read_bytes())
        for name,value in refs["inputs"].items():
            assert stamp((root/name).read_bytes()) == value
        assert replies == prepare(root,kits,refs)[1]
    assert kits == verify(roots,refs["builds"]) and sorted(os.sched_getaffinity(0)) == [0]
    assert prior.clean() == rev
    meta["raw"] = stamp(raw.read_bytes())
    record.write_text(json.dumps(meta,indent=1)+"\n")


def read(folder, seed):
    meta = json.loads((folder/"manifest.json").read_bytes())
    assert set(meta) == set("cpu model system python libc cc seed artifacts meter raw".split())
    assert meta.pop("seed") == seed and meta["cpu"] == [0]
    assert meta["model"] and meta["system"].startswith("Linux-") and "x86_64" in meta["system"]
    assert meta["python"] and len(meta["cc"]) == len(meta["libc"]) == 2
    assert meta["artifacts"] == identity(meta["artifacts"]["revision"])
    prior.check_stamp(meta["meter"])
    raw = folder/"raw.csv"
    assert meta.pop("raw") == stamp(raw.read_bytes())
    groups = {}
    with raw.open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == FIELDS
        for row,key in zip(reader,schedule(seed),strict=True):
            assert row[:6] == list(map(str,key))
            a,b,x,y = map(int,row[6:])
            assert a > 0 and b > 0 and x >= 0 and y >= 0
            assert row[6:] == list(map(str,(a,b,x,y)))
            groups.setdefault(key[1:-1],[]).append((key[-1],a,b,x,y))
    assert len(groups) == 216 and sum(map(len,groups.values())) == 64512
    for (_,name,_,_),values in groups.items():
        assert len(values) == rounds(name)
        assert sum(row[0]=="AB" for row in values)*2 == len(values)
    return meta,groups


def report(parent, details):
    series = [read(parent/label,seed) for label,seed in SEEDS.items()]
    assert series[0][0] == series[1][0]
    passed = True
    for seed,(_,groups) in zip(SEEDS.values(),series,strict=True):
        cells = {}
        for (cmd,name),tag in product(CASES,TAGS):
            key = cmd,name,tag
            with patch.object(array_cost,"ROUNDS",rounds(name)):
                cells[key] = array_cost.assess(groups[(*key,"candidate")],groups[(*key,"control")])
        print("seed command name tag",*next(iter(cells.values()))[0],"gate")
        for key,(metrics,gate) in cells.items():
            if details or gate != "pass":
                print(seed,*key,*map(display,metrics.values()),gate)
        for label,names in (("large",(*prior.LARGE,"large")),("write",("write",)),
                            ("errors",(*SINGLE[1:],"errors")),("mixed",("mixed",))):
            rows = [v for k,v in cells.items() if k[1] in names]
            good = sum(g == "pass" for _,g in rows)
            passed &= good == len(rows)
            print(seed,label,good,"/",len(rows))
            for col in ("ratio","AB","BA","AA","AA_AB","AA_BA","RSS_ratio",
                        "peak_A","peak_B","peak_AA"):
                values = [m[col] for m,_ in rows if m.get(col) is not None]
                if values:
                    print(" ",col,display(min(values)),display(max(values)))
    print("both series","pass" if passed else "hold")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path)
    action.add_argument("--parent", type=Path, default=HERE/"dual-cost")
    p.add_argument("--kits", type=Path, nargs=2)
    p.add_argument("--details", action="store_true")
    args = p.parse_args()
    if not __debug__ or bool(args.new) != bool(args.kits):
        p.error("keep assertions, pair --new with --kits OLD NEW")
    if args.new:
        if args.new.resolve().is_relative_to(HERE.parents[1]):
            p.error("new destination must be outside the checkout")
        args.new.mkdir()
        for label,seed in SEEDS.items():
            collect(args.new/label,args.kits,seed)
    report(args.new or args.parent, args.details)
