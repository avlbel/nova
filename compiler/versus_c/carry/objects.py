"""Reissue all fourteen applications for disassembly, never inside a timed interval."""
import argparse
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

import direct
from versus_c.neighbors import machine as m


def collect():
    version = sp.check_output(["objdump","--version"],text=True).splitlines()[0]
    rows = []
    with TemporaryDirectory() as work:
        for cc in direct.CC:
            for mode,sources in direct.matrix().items():
                folder = Path(work)/f"{cc}_{mode}"
                build = direct.build(folder,cc,mode,sources)
                # The decoder distinguishes languages. Keep a separate key for the variant.
                if mode in direct.BASES:
                    build["mode"] = "c"
                for i,text in enumerate(sources):
                    row = m.inspect(folder,build,i,text,version)
                    row["mode"] = mode
                    del row["checksum"]
                    rows.append(dict(**row,checksum=direct.digest(m.compact(row))))
    return rows


def check(rows,runs):
    assert len(rows)==112 and len({r["objdump"] for r in rows})==1
    fields = ("local","to_fn","calls","unknown","loops","jcc","cmov","packed","fn_packed","trap")
    print("cc variant bytes",*fields)
    cursor = iter(rows)
    for cc in direct.CC:
        for mode,sources in direct.matrix().items():
            group = []
            size = 0
            for i,text in enumerate(sources):
                row = next(cursor)
                group.append(row)
                assert row["checksum"]==direct.digest(m.compact(
                    {k:v for k,v in row.items() if k!="checksum"}))
                assert (row["cc"],row["task"],row["mode"],int(row["i"]))==(cc,"E",mode,i)
                assert row["input"]==direct.digest(text)
                unit = text if mode in direct.BASES else direct.t.unit(None,"E",mode,i,text)
                assert row["unit"]==direct.digest(unit)
                assert len(bytes.fromhex(row["obj"]))==32
                for run in runs:
                    build = run.builds[cc,mode]
                    assert all(row[k]==str(build[k]) for k in m.BUILD)
                sections = json.loads(row["sections"])
                bodies = json.loads(row["bodies"])
                size += sum(sections.values())
                for b in bodies.values():
                    assert 0<=b["offset"]<b["offset"]+b["size"]<=sections[b["section"]]
                assert all(row[k]==str(v) for k,v in m.summarize(bodies,i).items())
            assert size==int(group[0]["lib_text"])
            print(cc,mode,size,*(sum(int(r[k]) for r in group) for k in fields))
    assert next(cursor,None) is None


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new",type=Path)
    p.add_argument("--archive",type=Path,default=direct.HERE/"objects.csv")
    p.add_argument("--first",type=Path,default=direct.HERE/"first")
    p.add_argument("--repeat",type=Path,default=direct.HERE/"repeat")
    args = p.parse_args()
    if not __debug__ or args.new and args.new.exists():
        p.error("keep assertions and use a fresh path for --new")
    m.check()
    runs = direct.both(args.first,args.repeat)
    rows = collect() if args.new else direct.native.read(args.archive)
    check(rows,runs)
    if args.new:
        direct.native.write(args.new,rows)
