"""Price the complete text delivered to the agent, including commands."""
from argparse import ArgumentParser
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import shlex
import subprocess as sp
from tempfile import TemporaryDirectory

from align_price import requests, transfer
from reader import encode, tokens
import rcs_packet as packet

HERE = Path(__file__).resolve().parent
MODES = ("align","force","choose")
PREFIX = "compiler/trials/readpacks/"


def command(mode):
    if mode=="align":
        return [PREFIX+"reader.py","--bytes","--align","--"]
    return [PREFIX+"rcs_trial.py","--"+mode,"--"]


def pairs():
    with (HERE/"aligned.csv").open(newline="") as stream:
        old = iter(list(csv.DictReader(stream)))
    for sample,episode,base,files in requests():
        if sample=="versions":
            yield sample,episode,base,files,next(old)
    for sample,episode,files in transfer():
        yield sample,episode,sample,files,next(old)
    assert next(old,None) is None
    data = json.loads((HERE/"edit/locked.json").read_text())
    seen = set()
    for seat,(block,order,form) in data["frozen"]["seats"].items():
        if form!="full":
            continue
        rows = [json.loads(v) for v in (HERE/f"edit/logs/{seat}.jsonl").read_text().splitlines()]
        cards = [r["text"] for r in rows if r["args"]==["card"]]
        for task,text in zip(order,cards,strict=True):
            assert digest(text.encode())==data["frozen"]["cards"][f"{block}-{task}-full"]
            _,pair = text.split("=== a.nova ===\n")
            a,b = pair.split("=== b.nova ===\n")
            name = task+str(block)
            assert name not in seen
            seen.add(name)
            yield "edit",name,"edit",[("old/"+name+".nova",a.encode()),("new/"+name+".nova",b.encode())],None
    assert len(seen)==8


def digest(b):
    return sha256(b).hexdigest()


def diff(a,b):
    with TemporaryDirectory() as work:
        (Path(work)/"a").write_bytes(a)
        (Path(work)/"b").write_bytes(b)
        proc = sp.run(["diff","-n","--","a","b"],cwd=work,capture_output=True,timeout=5,
                      env={"LC_ALL":"C"})
        assert not proc.stderr and proc.returncode==int(a!=b)
        return proc.stdout


def row(sample,episode,base,files,old):
    paths = [k for k,_ in files]
    table = dict(sample=sample,episode=episode,base=base,paths=json.dumps(paths),
                 blobs=" ".join(digest(b) for _,b in files))
    if old:
        assert json.loads(old["paths"])==paths
        for key in ("episode","base","blobs"):
            assert old[key]==table[key]
    def cost(args):
        return tokens(shlex.join(args))
    a,b = [v for k,v in files]
    delta = diff(a,b)
    table.update(cat=sum(cost(["cat","--",k])+tokens(v.decode()) for k,v in files),
                 external_cmd=cost(["cat","--",paths[0]])+cost(["diff","-n","--",*paths]),
                 external_reply=tokens(a.decode())+tokens(delta.decode()),diff_hash=digest(delta))
    table["external"] = table["external_cmd"]+table["external_reply"]
    actual = dict(align=encode(files,align=True),force=packet.encode(files),choose=packet.choose(files))
    header = packet.reader.header([[k,len(b)] for k,b in files])
    assert actual["force"] == header+packet.NOTE+a+b"\n"+delta
    assert actual["choose"] == min((actual["align"],actual["force"]),key=len)
    for mode,wire in actual.items():
        assert packet.decode(wire)==files
        table[mode+"_hash"] = digest(wire)
        table[mode+"_bytes"] = len(wire)
        table[mode+"_cmd"] = cost(["python3","-B",*command(mode),*paths])
        table[mode+"_reply"] = tokens(wire.decode())
        table[mode] = table[mode+"_cmd"]+table[mode+"_reply"]
    if old:
        for key in ("align_hash","align_bytes","align_cmd","align_reply","align"):
            assert str(table[key])==old[key]
        assert int(old["both"])==table["cat"]
    return table


def report(rows):
    for sample in ("versions","no_merge","no_large","early","local","edit"):
        if sample=="no_merge":
            group = [r for r in rows if r["sample"]=="versions" and not r["episode"].startswith("5944e5b4")]
        elif sample=="no_large":
            group = [r for r in rows if r["sample"]=="versions" and
                     Path(json.loads(r["paths"])[0]).name not in ("emit.nova","scalar.nova","locals.nova")]
        else:
            group = [r for r in rows if r["sample"]==sample]
        selected = sum(r["choose_hash"]==r["force_hash"] for r in group)
        print(sample,len(group),"selected",selected,"bytes saved",sum(r["align_bytes"]-r["choose_bytes"] for r in group))
        total = sum(r["choose"] for r in group)
        for key in ("cat","external",*MODES):
            base = sum(r[key] for r in group)
            win = sum(r["choose"]<r[key] for r in group)
            loss = sum(r["choose"]>r[key] for r in group)
            print(key,base,"command",sum(r.get(key+"_cmd",0) for r in group) if key!="cat" else "-",
                  "gain",round(100*(1-total/base),4),"W/T/L",win,len(group)-win-loss,loss)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--new",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    rows = [row(*item) for item in pairs()]
    assert len(rows)==146
    buf = io.StringIO()
    table = csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
    table.writeheader()
    table.writerows(rows)
    data = buf.getvalue().encode()
    if args.new:
        with args.new.open("xb") as out:
            out.write(data)
    else:
        assert data==(HERE/"rcs_prices.csv").read_bytes()
    report(rows)
