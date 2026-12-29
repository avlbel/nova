"""Reissue or audit the B4 prefix guard, including the otherwise hidden second answer."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from dual_check import (DATA, TAGS, cases, controls, invocation, matrices, validate_move)
from dual_order import checks, digest, dumps, python_error, unpack
from front_cases import cases as extra
from loan_kits import manifest

HOME = Path(__file__).resolve().parent
SAVED = HOME/"front-order"
TRACE = ("move-keep","move-keep-between","move-move","keep-keep")


def samples():
    old = [*cases(), *controls()]
    current = list(extra())
    assert len(old) == 810 and len(current) == len({s[0] for s in current})
    assert next(r[2] for r in old if r[1]=="later link")==current[0][1]
    return [("old",str(i),raw,"move" if label=="later link" else "keep")
            for i,(_,label,raw,_) in enumerate(old)] + [("new",*row) for row in current]


def expected_offsets(label, raw, changed):
    pieces = label.split("-two-")
    assert len(pieces) == 2 and pieces[1] in TRACE
    first, second = pieces[1].split("-")[:2]
    result = []
    pos = 0
    for target in (first, second):
        pos = raw.index(b"x[t(&mut x,0)]",pos)
        mark = raw.index(b"&",pos)
        if changed and target == "move":
            mark = raw.index(b",x", raw.index(b"=",pos)) + 1
        result.append([mark,mark+1])
        pos += 1
    return result


def hidden(binary, raw, expected, label, changed):
    status, out, err = invocation(binary, raw)
    assert (status,err)==(2,expected)
    rows = [list(map(int,r.split())) for r in out.splitlines()]
    assert len(rows)==2 and rows[0][0]<rows[1][0]
    assert [r[1:] for r in rows]==expected_offsets(label,raw,changed), (label,rows)
    return rows


def issue(folder, programs, prefix):
    refs = matrices(DATA)[1]["B"]
    observations = []
    tools = {}
    with TemporaryDirectory() as work:
        for tag in TAGS:
            kit = folder/tag
            trace = folder/(tag+"-trace")
            tools[tag] = manifest(kit)
            ref = refs[tag]["e0c0p0"]
            for name in (("prefix.h","c11.sh") if prefix else tools[tag]):
                assert tools[tag][name]==ref[name][1]
            tools[tag]["trace"] = digest(trace.read_bytes())
            lines = checks(kit,programs,Path(work))
            assert lines == checks(kit,programs[::-1],Path(work))[::-1]
            records = []
            for (group,label,raw,_),line in zip(programs,lines,strict=True):
                response = json.loads(line)
                code = spans = None
                for name in ("check","emit"):
                    status, out, err = invocation(kit/name,raw)
                    if line==b"0\n":
                        assert status==0 and not err and bool(out)==(name=="emit")
                        if out:
                            code = [len(out),digest(out)]
                    else:
                        assert (status,out,err)==(2,b"",line), (group,label,name)
                if "-two-" in label:
                    spans = hidden(trace,raw,line,label,prefix)
                records.append([group,label,digest(raw),response,code,spans])
            if not observations:
                observations = records
            assert observations == records, tag
    return dict(tools=tools, records=observations)


def row_bytes(row):
    return (dumps(row[3])+"\n").encode()


def audit(programs, stock, trial):
    prior = [json.loads(r) for r in (DATA/"positions.jsonl").read_bytes().splitlines()]
    outputs = json.loads((DATA/"outputs.json").read_bytes())
    summary = Counter()
    refs = matrices(DATA)[1]["B"]
    for side in (stock, trial):
        assert set(side["tools"]) == set(TAGS)
        for tag, files in side["tools"].items():
            ref = refs[tag]["e0c0p0"]
            assert set(files) == {"check","emit","check-series","SHA256SUMS","prefix.h","c11.sh","trace"}
            assert all(len(bytes.fromhex(value))==32 for value in files.values())
            for name in files:
                if name in ("prefix.h","c11.sh") or (side is stock and name!="trace"):
                    assert files[name]==ref[name][1]
    for program,before,after in zip(programs,stock["records"],trial["records"],strict=True):
        group,label,raw,expected = program
        key = group+"-"
        assert before[:3]==after[:3]==[group,label,digest(raw)]
        assert before[4]==after[4]
        if group=="old":
            archived = prior[int(label)]
            assert archived[3]==before[2] and archived[7]==before[3]
            assert outputs.get(label)==before[4]
        changed = before[3]!=after[3]
        assert changed==(expected=="move"), (label,expected,before[3],after[3])
        a,b = row_bytes(before), row_bytes(after)
        x,y = unpack(raw,a), unpack(raw,b)
        assert x["code"]==y["code"]
        py = python_error(raw)
        if changed:
            validate_move(raw,a,b,py)
            summary[key+"move"] += 1
        elif a==b"0\n":
            assert py[0]=="ok" and before[4][0]>0 and len(bytes.fromhex(before[4][1]))==32
            assert group=="old" or expected=="accept"
            summary[key+"accept"] += 1
        else:
            assert before[4] is None and expected=="keep"
            summary[key+"keep"] += 1
            if py!=("E_BORROW",x["pos"]) and x["code"]=="B4_BORROW":
                summary[key+"residual"] += 1
        if "-two-" in label:
            assert [r[0] for r in before[5]]==[r[0] for r in after[5]]
            for row,mode in ((before,False),(after,True)):
                assert [r[1:] for r in row[5]]==expected_offsets(label,raw,mode)
            summary["two"]+=1
        else:
            assert before[5] is after[5] is None
    return dict(summary)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--kits", type=Path, nargs=2)
    p.add_argument("--out",type=Path)
    opt = p.parse_args()
    if not __debug__ or bool(opt.kits)!=bool(opt.out):
        p.error("keep assertions, use --kits together with --out")
    programs = samples()
    saved = opt.out or SAVED
    if opt.kits:
        saved.mkdir()
        for i,root in enumerate(opt.kits):
            data = issue(root,programs,bool(i))
            (saved/("prefix.json" if i else "stock.json")).write_text(json.dumps(data,ensure_ascii=False,indent=1)+"\n")
    stats = audit(programs, *(json.loads((saved/name).read_text()) for name in ("stock.json","prefix.json")))
    print(json.dumps(stats,sort_keys=True))
