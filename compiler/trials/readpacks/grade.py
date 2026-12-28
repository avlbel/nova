"""Keep the entire old scoring and cost model. Substitute only seating and read replies."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

from present import HERE, seats, response, edit
from common import save
import assess
import charge
import frozen
import report
import runpacks


def assignments():
    # The archived judge calls the second arm 'excerpt'. The present benchmark
    # never prints diagnostic excerpts, not even for the second arm.
    return {k:dict(s,excerpt=s["packed"]) for k,s in seats().items()}


def unpacked(setup,task,log,count):
    old=dict(setup,packed=False)
    same_requests = []
    for i,r in enumerate(log):
        text=r["text"]
        if edit.phase(log[:i],r["args"])=="card":
            from present import NOTICE
            if setup["packed"]:
                assert text.endswith("\n"+NOTICE)
                text=text.removesuffix("\n"+NOTICE)
        elif r["args"][0]=="read":
            text=response(None,task,old,log[:i],r["args"])
        same_requests.append(dict(r,text=text))
    plain=charge.charge(old,task,same_requests,count)
    return plain


def evaluate(kit,san,record):
    import tiktoken
    codec=tiktoken.get_encoding("o200k_base")
    def count(s):
        return len(codec.encode_ordinary(s))
    frozen.verify()
    if kit:
        frozen.checked_kit(kit)
    original = assess.validate
    def validate(*args):
        with patch.object(edit,"response",response):
            original(*args)

    with patch.object(assess,"ROOT",HERE), patch.object(assess,"assignments",assignments), \
         patch.object(assess,"validate",validate):
        facts,programs,costs=assess.evaluate(kit,san)
    for name,value in (("grades",facts),("programs",programs)):
        path=HERE/(name+".json")
        if record:
            save(path,value)
        assert json.loads(path.read_text())==value
    print("texts",len(facts),"programs",{m:len(p) for m,p in programs.items()})
    data = []
    for row,log in costs:
        price=charge.charge(seats()[row["seat"]],row["task"],log,count)
        reads=[r for r in log if r["args"][0]=="read" and r["text"]!=edit.DENIED]
        grouped=sum(r["text"].startswith("@") for r in reads)
        singles=sum(len(r["args"])==2 for r in reads)
        setup=seats()[row["seat"]]
        assert setup["packed"]==bool(row["excerpt"])
        plain=unpacked(setup,row["task"],log,count)
        assert not price.keys() & row.keys()
        data.append(dict(row,**price,grouped=grouped,singles=singles,
                         ungrouped=plain["charged"]))
    table=[{("packed" if k=="excerpt" else k):v for k,v in row.items()} for row in data]
    path=HERE/"scores.csv"
    if record:
        runpacks.native.write(path,table)
    assert runpacks.native.read(path)==[{k:str(v) for k,v in r.items()} for r in table]
    return data


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--kit",type=Path)
    parser.add_argument("--sanitize",action="store_true")
    parser.add_argument("--record",action="store_true")
    parser.add_argument("--runtime",action="store_true")
    args=parser.parse_args()
    if not __debug__ or ((args.sanitize or args.record) and not args.kit
                         or args.record and args.sanitize):
        parser.error("keep assertions, record a fresh run separately")
    rows=evaluate(args.kit,args.sanitize,args.record)
    for arm in (0,1):
        chosen=[r for r in rows if r["excerpt"]==arm]
        print(arm,{key:sum(r[key] for r in chosen) for key in ("grouped","singles","ungrouped")})
    report.show(rows,runpacks.results() if args.runtime else {})
    if args.runtime:
        print("B4 vs all three C, nova vs ordinary C only")
        report.show(rows,runpacks.results(strong=True))


if __name__=="__main__":
    main()
