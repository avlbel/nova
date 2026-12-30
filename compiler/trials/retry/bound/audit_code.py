"""Audit the entire generated C diff, including the public and slow bodies."""
from collections import Counter
import json
from pathlib import Path
import re

import bound_meter as b

HERE = Path(__file__).resolve().parent
SITE = re.compile(r'^check\(t[0-9]+<=SIZE_MAX-\(\(size_t\)UINT64_C\(1\)\),"overflow","([0-9]+:[0-9]+)"\);$')


def audit(before,after,plan):
    old,new = before.splitlines(keepends=True),after.splitlines(keepends=True)
    sites = {s for v in plan["sites_by_field"].values() for s in v}
    assert len(sites)==plan["removed"]==6
    i = 0
    removed = []
    for line in old:
        if i<len(new) and new[i]==line:
            i += 1
        else:
            match = SITE.fullmatch(line.removesuffix("\n"))
            assert match and line.endswith("\n")
            removed.append(match[1])
    assert i==len(new) and Counter(removed)==Counter(sites)
    for pos in sites:
        suffix = ',"overflow","'+pos+'");\n'
        assert before.count(suffix)==2 and after.count(suffix)==1
    return removed


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    files = b.m.p.speed.inputs()
    for task in b.tasks:
        for block in range(6):
            before,_ = b.source(task,files,block,"word")
            after,plan = b.source(task,files,block,"bound")
            removed = audit(before,after,plan)
            for cc in b.CC:
                rows = (HERE/"checks"/f"{task}-{cc}.jsonl").read_text().splitlines()
                hashes = {r["name"]:r["source"] for r in map(json.loads,rows) if r["block"]==block}
                assert hashes["word"]==b.m.p.speed.digest(before.encode())
                assert hashes["bound"]==b.m.p.speed.digest(after.encode())
            print(task,block,*removed)
