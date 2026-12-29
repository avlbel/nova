"""Audit the private assignment change. Offline by default. No binary installation."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from dual_cases import cases
from dual_more import controls
from dual_order import DATA as BASELINE, ARCHIVED, checks, digest, dumps, python_error, unpack
from loan_kits import ORDER, manifest
from loan_order_oracle import message
from series_install import TAGS

HERE = Path(__file__).resolve().parent
DATA = HERE / "dual-site"
FAMILIES = {"B":"shrink.json", "B-plain":"plain.json"}
MODES = tuple("e%dc%dp%d" % tup for tup in product(range(2), repeat=3))
SEAL = "4d6affe7a459c5aab8c3fb062dca27861c67961896b9b6e699654c3c072a3941"


def matrices(folder):
    parent = json.loads((HERE/"loan-install/refs.json").read_bytes())
    child = {family: json.loads((folder/path).read_bytes()) for family, path in FAMILIES.items()}
    keys = {*ORDER, "SHA256SUMS", "generator.c", "generator.nova", "check.c", "check.nova"}
    assert parent.keys() == child.keys()
    free = {}
    deltas = {}
    shares = {}
    for family in FAMILIES:
        assert set(parent[family]) == set(child[family]) == set(TAGS)
        for tag in TAGS:
            a = parent[family][tag]
            b = child[family][tag]
            assert set(a) == set(b) == set(MODES)
            for mode in MODES:
                x, y = a[mode], b[mode]
                assert x.keys() == y.keys() == keys
                raw = "".join(f"{y[f][1]}  {f}\n" for f in ORDER).encode()
                assert y["SHA256SUMS"] == [len(raw), digest(raw)]
                for name, (size, sha) in y.items():
                    assert type(size) is int and size > 0 and len(bytes.fromhex(sha)) == 32
                    if name in ("prefix.h", "c11.sh"):
                        assert y[name] == x[name]
                    if name.endswith(".nova"):
                        assert size <= 131072
                        free[name] = min(free.get(name, 131072), 131072 - size)
                    if name != "SHA256SUMS":
                        split = mode[3] if name.startswith("check") else mode[1]
                        packed = mode[5] if name == "generator.nova" else 0
                        profile = tag.split("-")[0] if name.endswith((".nova", ".c")) else tag
                        key = family, profile, name, split, packed
                        assert shares.setdefault(key, y[name]) == y[name]
                    deltas.setdefault(name, []).append(size-x[name][0])
    sizes = {k:[min(v), max(v)] for k, v in deltas.items()}
    return parent, child, dict(free=free, deltas=sizes)


def validate_move(raw, old, new, py):
    before, after = unpack(raw, old), unpack(raw, new)
    assert before["code"] == after["code"] == "B4_BORROW"
    assert before["pos"] != after["pos"] and py == ("E_BORROW", after["pos"])
    start = after["span"][0]
    assert b"=" in raw[before["span"][1]:start]
    text = raw.decode()
    assert message(text, len(raw[:start].decode())) == new


def evaluate(rows, pairs):
    old_rows = (BASELINE/"results.jsonl").read_bytes()
    assert digest(old_rows) == ARCHIVED
    base = old_rows.splitlines()
    result = []
    moves = Counter()
    codes = Counter()
    ok = 0
    for i, ((group, label, raw, expected), (old, new)) in enumerate(zip(rows, pairs, strict=True)):
        diag = unpack(raw, old)
        py = python_error(raw)
        sample = [group, label, digest(raw), json.loads(old), *py]
        if i < len(base):
            assert dumps(sample).encode() == base[i]
        else:
            assert type(expected) is bool and expected == (new != old), (group, label)
        if group == "cross":
            split, verdict, target = expected
            assert old == verdict and py == target
            if old != new:
                assert split == "both"
        if old != new:
            validate_move(raw, old, new, py)
            moves[group] += 1
        codes[diag["code"]] += 1
        ok += old == b"0\n"
        result.append(dumps([i, *sample, json.loads(new)])+"\n")
    assert len(base) == 716 and len(rows) == 810
    assert moves["cross"] * 10 >= 182
    assert moves == dict(cross=60, old=15, mini=2, edge=1, limits=4, counter=2, rename=60, guard=2)
    stats = dict(cases=len(rows), distinct=len({r[2] for r in rows}), moves=moves,
                 accepted=ok, diagnoses=codes)
    return "".join(result).encode(), stats


def invocation(tool, source):
    cmd = [tool] + (["--diagnostics=json"] if tool.name == "emit" else [])
    p = sp.run(cmd, input=source, capture_output=True, timeout=30)
    return p.returncode, p.stdout, p.stderr


def replay(roots, refs, rows, tmp):
    # Compare every check-series installation. Equal standalone ELF files
    # are run once per side, after validating every member of every kit.
    batches = []
    code = {}
    audit = []
    for side, (root, ref) in enumerate(zip(roots, refs, strict=True)):
        known = set()
        shared = None
        for family, tag, mode in product(FAMILIES, TAGS, MODES):
            kit = root/family/(tag if mode == "e0c0p0" else tag+"-"+mode)
            files = ref[family][tag][mode]
            actual = manifest(kit)
            assert actual == {k:files[k][1] for k in (*ORDER, "SHA256SUMS")}
            lines = checks(kit, rows, tmp)
            if shared is None:
                shared = lines
            assert shared == lines, (kit, "series")
            for cmd in ("check", "emit"):
                key = cmd, actual[cmd]
                if key in known:
                    continue
                known.add(key)
                for i, ((group, label, raw, _), line) in enumerate(zip(rows, lines, strict=True)):
                    status, out, err = invocation(kit/cmd, raw)
                    if line == b"0\n":
                        assert status == 0 and not err and bool(out) == (cmd == "emit")
                        if out:
                            assert code.setdefault(i, out) == out, (kit, group, label)
                    else:
                        assert (status, out, err) == (2, b"", line), (kit, group, label)
        audit.append(sorted(known))
        batches.append(shared)
    return zip(*batches, strict=True), {str(i):[len(c), digest(c)] for i,c in code.items()}, audit


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--kits", type=Path, nargs=2, metavar=("OLD", "PRIVATE"))
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.new and (not args.kits or args.new.exists() or args.new.resolve().is_relative_to(HERE.parents[1])):
        parser.error("--new requires --kits and a fresh destination outside the checkout")
    rows = [*cases(), *controls()]
    folder = args.kits[1] if args.kits else DATA
    old, new, metrics = matrices(folder)
    if args.kits:
        with TemporaryDirectory() as work:
            pairs, code, audit = replay(args.kits, [old, new], rows, Path(work))
    else:
        entries = [json.loads(row) for row in (DATA/"positions.jsonl").read_bytes().splitlines()]
        pairs = [tuple((dumps(row[i])+"\n").encode() for i in (4,7)) for row in entries]
        code = json.loads((DATA/"outputs.json").read_bytes())
        audit = json.loads((DATA/"tools.json").read_bytes())
    pairs = list(pairs)
    data, stats = evaluate(rows, pairs)
    assert set(code) == {str(i) for i,(a,b) in enumerate(pairs) if a == b"0\n"}
    assert all(type(size) is int and size>0 and len(bytes.fromhex(h))==32 for size,h in code.values())
    for ref, tools in zip((old,new),audit,strict=True):
        expected = {(cmd, ref[f][t][m][cmd][1])
                    for f,t,m,cmd in product(FAMILIES,TAGS,MODES,("check","emit"))}
        assert sorted(expected) == [tuple(p) for p in tools]
    stats.update(metrics)
    stats["standalone"] = [len(items) for items in audit]
    payload = {"positions.jsonl":data}
    for path in FAMILIES.values():
        payload[path] = (folder/path).read_bytes()
    for name,obj in (("outputs",code),("tools",audit),("summary",stats)):
        payload[name+".json"] = (json.dumps(obj,sort_keys=True,indent=1)+"\n").encode()
    seal = digest(b"".join(k.encode()+b"\0"+digest(payload[k]).encode() for k in sorted(payload)))
    print(json.dumps(stats,sort_keys=True))
    print(seal)
    if args.new:
        args.new.mkdir()
        for path,raw in payload.items():
            (args.new/path).write_bytes(raw)
    else:
        assert seal == SEAL
        for path,raw in payload.items():
            assert (DATA/path).read_bytes() == raw, path


if __name__ == "__main__":
    main()
