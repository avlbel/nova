"""Cross-check the private deletions against forward path enumeration and the archived inputs."""
from collections import Counter
import json

from count_trial import HERE, old, base, sources, passing, study, checked, EXTRA, digest
from audit_paths import vectors
from audit_code import SITE
from model import FIELDS
from boundaries import inputs


def compare(before,after,positions):
    lines = iter(after.splitlines(keepends=True))
    next_line = next(lines,None)
    lost = []
    for line in before.splitlines(keepends=True):
        if line==next_line:
            next_line = next(lines,None)
        else:
            match = SITE.fullmatch(line.removesuffix("\n"))
            assert match and line.endswith("\n")
            lost.append(match[1])
    assert next_line is None and Counter(lost)==Counter(positions)
    for position in positions:
        token = ',"overflow","'+position+'");\n'
        assert before.count(token)==2 and after.count(token)==1


def edges(raw):
    rows = [json.loads(l) for l in (HERE/"boundaries.jsonl").read_text().splitlines()]
    saved = [json.loads(l) for l in (base.HERE/"boundaries.jsonl").read_text().splitlines()]
    assert len(rows)==len(saved)==16
    feed,reply = map(digest,inputs())
    for r,previous in zip(rows,saved):
        assert (r["cc"],r["san"],r["name"])==(previous["cc"],previous["san"],
                                             previous["name"].replace("lookup","count"))
        assert r["feed"]==previous["feed"]==feed and r["reply"]==previous["reply"]==reply
        assert r["source"]==digest(raw[r["name"]].encode()) and r["cases"]==987
        assert r["public"]==rows[0]["public"] and r["owner"]==rows[0]["owner"]
        assert r["public"]["traps"]==27 and r["public"]["ok"]==25
        assert r["owner"]["first"]=="64:15" and r["owner"]["traps"]==2
    return dict(cases=sum(r["public"]["cases"] for r in rows),
                public_traps=sum(r["public"]["traps"] for r in rows),
                sequences=sum(r["cases"] for r in rows),
                scan_traps=sum(r["owner"]["traps"] for r in rows))


def verify():
    text = (old.HERE/"profile.nova").read_text()
    fields = [k for k in FIELDS if not k.startswith(("max_","last_"))]
    paths,sites = vectors(text,"step",fields)
    assert len(paths)==14 and len(sites)==12 and all(len(v)==1 for v in sites.values())
    assert all(max(v)==1 for v in zip(*paths,strict=True))
    raw,plans,_ = sources()
    c = passing.Compiler(text,opt_ranges=True)
    c.build(library=True)
    with study():
        assert raw==checked()[0]
    for name in EXTRA:
        before = raw[name.replace("count","carry")]
        after = raw[name]
        assert plans[name]["scan"]["step"]["sites"]==sites
        compare(before,after,[v[0] for v in sites.values()])
        # All checked functions except the owner occur verbatim.
        assert all(after.count(body)==1 for fn,body in c.done.items() if fn!="scan")
    return dict(paths=len(paths),sites=sites,edges=edges(raw))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    print(json.dumps(verify(),sort_keys=True,indent=1))
