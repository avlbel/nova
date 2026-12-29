"""Reaudit the saved assignment diagnostics or repeat them on trusted B4 kits."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import resource
import subprocess as sp
from tempfile import TemporaryDirectory

from dual_cases import cases, COUNTERS, L, R
from loan_mixed import series
from subset import Compiler, Error
import loan_order_oracle as model

HERE = Path(__file__).resolve().parent
BASE = Path(model.__file__).resolve().parent
DATA = HERE / "dual-order"
ARCHIVED = "1ca6ce4a930e82294489828cf04a3306af438a933ff87d7e3243efa49941d084"
TAGS = tuple(product(("B", "B-plain"), ("owner-gcc", "owner-clang", "counter-gcc", "counter-clang")))
TOOLS = ("check", "check-series", "emit", "prefix.h")
PROGRAM = """fn f(x:&mut Array<usize>,a:usize,b:usize){
    x[10/a]=100/b
}
"""
DRIVER = """
int main(int argc, char **argv){
    size_t values[2] = {23,35};
    Array_0_usize arr={.len=2,.data=values};
    fn_f(&arr, strtoul(argv[1],0,10),strtoul(argv[2],0,10));
    printf("%zu %zu\\n",values[0],values[1]);return 0;
}
"""
INPUTS = (("0","0"), ("0","2"), ("1","0"), ("1","2"), ("10","4"), ("11","5"))


def digest(raw):
    return sha256(raw).hexdigest()


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def python_error(raw):
    try:
        Compiler(raw.decode()).build(library=True)
    except Error as e:
        return e.code, e.pos
    return "ok", None


def manifests(root):
    refs = json.loads((BASE / "loan-install/refs.json").read_text())
    out = {}
    for family, tag in TAGS:
        files = refs[family][tag]["e0c0p0"]
        hashes = {tool: files[tool][1] for tool in TOOLS}
        if root:
            for file, sha in hashes.items():
                assert digest((root/family/tag/file).read_bytes()) == sha, (family, tag, file)
        out[family+"/"+tag] = hashes
    return out


def checks(kit, rows, tmp):
    paths = [tmp / f"in{i}.nova" for i in range(16)]
    batch = []
    for i in range(0, len(rows), 16):
        group = rows[i:i+16]
        for path, (_, _, raw, _) in zip(paths, group):
            path.write_bytes(raw)
        batch.extend(series(kit, paths[:len(group)]))
    for (group, label, raw, _), line in zip(rows, batch, strict=True):
        if group not in ("mini", "edge"):
            continue
        for cmd in (("check",), ("emit", "--diagnostics=json")):
            p = sp.run([kit/cmd[0], *cmd[1:]], input=raw, capture_output=True, timeout=30)
            if line == b"0\n":
                assert (p.returncode, p.stderr, bool(p.stdout)) == (0, b"", cmd[0]=="emit")
            else:
                assert (p.returncode, p.stdout, p.stderr) == (2, b"", line), (kit, group, label)
    return batch


def runtime(tmp, cc, code):
    exe = tmp/"runtime"
    sp.run([cc, "-std=c11", "-O3", "-x", "c", "-", "-o", exe],
           input=code+DRIVER.encode(), cwd=tmp, check=True, timeout=45)
    result = []
    for pair in INPUTS:
        p = sp.run([exe, *pair], capture_output=True, cwd=tmp, timeout=10)
        result.append([list(pair), p.returncode, p.stdout.decode(), p.stderr.decode()])
    return result


def repeat(root, rows):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with TemporaryDirectory() as work:
        tmp = Path(work)
        py = Compiler(PROGRAM).build(library=True).encode()
        runs = {"python-"+cc: runtime(tmp, cc, py) for cc in ("gcc", "clang")}
        shared = None
        for family, tag in TAGS:
            kit = root/family/tag
            batch = checks(kit, rows, tmp)
            if shared is None:
                shared = batch
            assert shared == batch, (family, tag)
            p = sp.run([kit/"emit", "--diagnostics=json"], input=PROGRAM.encode(),
                       capture_output=True, timeout=30, check=True)
            assert p.stdout and not p.stderr
            code = (kit/"prefix.h").read_bytes() + p.stdout
            runs[family+"/"+tag] = runtime(tmp, tag.split("-")[1], code)
        return shared, runs


def assert_runs(runs, kit_ids):
    assert set(runs) == {*kit_ids, "python-gcc", "python-clang"}
    outcomes = [(-6, "", "2:13: Nova trap: zero divisor\n"),
                (-6, "", "2:7: Nova trap: zero divisor\n"),
                (-6, "", "2:13: Nova trap: zero divisor\n"),
                (-6, "", "2:5: Nova trap: index out of range\n"),
                (0, "23 25\n", ""), (0, "20 35\n", "")]
    expected = [[list(pair), *outcome] for pair, outcome in zip(INPUTS, outcomes, strict=True)]
    assert all(v == expected for v in runs.values())


def unpack(raw, line):
    d = json.loads(line)
    assert (dumps(d)+"\n").encode() == line
    if d == 0:
        return {"code":"ok", "pos":None}
    assert set(d) == {"code", "reason", "pos", "span"}
    if d["code"] == "B4_INPUT":
        assert (d["reason"], d["pos"], d["span"]) == ("size", None, None)
        assert len(raw) > 131072
    else:
        start, end = d["span"]
        assert 0 <= start < end <= len(raw)
        before = raw[:start].decode()
        assert d["pos"] == model.position(raw.decode(), len(before))
        if d["code"] == "B4_BORROW":
            assert d["reason"] == "overlap"
    return d


def side(raw, pos):
    if pos is None:
        return "-"
    lines = raw.decode().splitlines()
    i, col = map(int, pos.split(":"))
    if "=" not in lines[i-1]:
        return "*"
    return "L" if col <= lines[i-1].index("=") else "R"


def summary(rows, lines):
    old, cross, counts = Counter(), Counter(), Counter()
    seen, index, checks = set(), {}, []
    for (group, label, raw, modelled), line in zip(rows, lines, strict=True):
        b4 = unpack(raw, line)
        err, pos = python_error(raw)
        code, at = b4["code"], b4["pos"]
        counts[group] += 1
        seen.add(raw)
        assert (group, label) not in index
        index[group, label] = (code, at, err, pos)
        checks.append(dumps([group, label, digest(raw), json.loads(line), err, pos])+"\n")
        if group == "cross":
            split, expected, python = modelled
            assert (line, (err, pos)) == (expected, python), label
            cross[split] += 1
        if group == "old":
            old[code, err, side(raw, at), side(raw, pos), pos==at] += 1
        if group == "limits":
            assert err == "E_BORROW"
            expect = ("B4_INPUT" if label=="bytes131073" else "B4_PROFILE"
                      if label.startswith("lhs257") or label=="rhs257-ok" else "B4_BORROW")
            assert code == expect, (label, b4)
    assert counts == dict(old=169, mini=36, edge=34, counter=30, cross=432, limits=15)
    assert len(seen)==711
    assert cross == dict(ok=50, L=70, R=130, both=182)
    assert old["B4_BORROW","E_BORROW","L","R",False] == 20
    assert old["B4_BORROW","E_BORROW","L","L",True] == 25
    assert old["B4_BORROW","E_BORROW","R","R",True] == 16
    assert old["B4_BORROW","E_TYPE","L","R",False] == 15
    assert old["B4_BORROW","E_UNKNOWN","L","R",False] == 5
    assert_cases(index)
    return {"results.jsonl": "".join(checks),
            "summary.json": json.dumps({"counts":dict(counts), "distinct":len(seen),
                                       "cross":dict(cross), "old":[[*k,v] for k,v in sorted(old.items())]},
                                      indent=1)+"\n"}


def assert_cases(index):
    expect = {
        ("mini", "x[0]=0"): ("ok", None, "ok", None),
        ("mini", f"x[0]={R}"): ("B4_BORROW", "3:15", "E_BORROW", "3:15"),
        ("mini", f"x[{L}]=0"): ("B4_BORROW", "3:5", "E_BORROW", "3:5"),
        ("mini", f"x[{L}]={R}"): ("B4_BORROW", "3:5", "E_BORROW", "3:25"),
        ("mini", "x[false]=false"): ("B4_CHECK", "3:3", "E_TYPE", "3:10"),
        ("edge", "bad_first"): ("B4_CHECK", "1:49", "E_TYPE", "1:49"),
        ("edge", "bad_late"): ("B4_BORROW", "2:5", "E_TYPE", "4:49"),
        ("edge", "unknown_late"): ("B4_BORROW", "2:5", "E_UNKNOWN", "4:49"),
        ("edge", "dependent_late"): ("B4_BORROW", "3:5", "E_TYPE", "5:22"),
        ("edge", "dependent_after"): ("B4_BORROW", "2:5", "E_TYPE", "5:22"),
        ("edge", "root_miss"): ("B4_PROFILE", "2:4", "E_TYPE", "3:1"),
        ("edge", "first_fail"): ("B4_CHECK", "3:3", "E_TYPE", "3:3"),
        ("limits", "bytes131072"): ("B4_BORROW", "10:13", "E_BORROW", "10:48"),
    }
    for key, row in expect.items():
        assert index[key] == row, (key, index[key], row)
    for i, leaf in enumerate(COUNTERS):
        left = index["counter", f"x[{L}]=t(&mut x,{leaf})"]
        plain = index["counter", f"x[0]=t(&mut x,{leaf})"]
        assert left[:2] == ("B4_BORROW","3:5") and plain[0] == "B4_BORROW"
        expected = "E_UNKNOWN" if i in (0,6,9) else "E_TYPE" if i in (1,2,7,10) else "E_BORROW"
        assert left[2] == plain[2] == expected, leaf
        assert int(left[3].split(":")[1]) == int(plain[3].split(":")[1])+10


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--kits", type=Path)
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    root = args.kits.resolve(strict=True) if args.kits else None
    if args.new and (not root or args.new.exists() or args.new.resolve().is_relative_to(BASE.parents[1])):
        parser.error("--new requires --kits and a fresh destination outside the checkout")
    hashes = manifests(root)
    rows = list(cases())
    if root:
        lines, runs = repeat(root, rows)
    else:
        entries = (DATA/"results.jsonl").read_text().splitlines()
        lines = [(dumps(json.loads(row)[3])+"\n").encode() for row in entries]
        runs = json.loads((DATA/"runtime.json").read_text())
    assert_runs(runs, hashes)
    files = summary(rows, lines)
    files["runtime.json"] = json.dumps(runs, indent=1)+"\n"
    files["kits.json"] = json.dumps(hashes, indent=1, sort_keys=True)+"\n"
    assert digest(files["results.jsonl"].encode()) == ARCHIVED
    if args.new:
        args.new.mkdir()
        for name, text in files.items():
            (args.new/name).write_bytes(text.encode())
    else:
        for name, text in files.items():
            assert (DATA/name).read_bytes() == text.encode(), name
    print("716 observations, 711 distinct inputs, 432 independent predictions, 60 runtime outcomes")
    print("B4 kits executed" if root else "archive checked without executing B4")


if __name__ == "__main__":
    main()
