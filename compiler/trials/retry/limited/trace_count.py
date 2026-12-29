"""Summarize named direct calls. Do not equate static sites with copies."""
from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path

from build_cost import checks


def summarize(controls, observations):
    objects = checks(controls)
    groups = defaultdict(list)
    for line in observations.read_text().splitlines():
        task, cc, b, name, sha, carried, rows = json.loads(line)
        assert objects.pop((task,cc,b,name))["object"] == sha
        assert set(rows) == {"fn_"+task,"trial"}
        for label, calls in rows.items():
            assert all(int(v)>0 for v in calls.values())
            assert all(k[6:] in carried for k in calls if k.startswith("value:"))
            groups[task,cc,name,label].append(calls)
    assert not objects
    print("task cc arm function min max blocks targets")
    for key, records in sorted(groups.items()):
        assert len(records)==6
        names = {k for calls in records for k in calls if k.startswith("value:")}
        sites = [sum(c.get(k,0) for k in names) for c in records]
        print(*key, min(sites), max(sites), sum(n>0 for n in sites),
              ",".join(sorted(k[6:] for k in names)) or "-")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("checks", type=Path)
    p.add_argument("trace", type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    summarize(opt.checks, opt.trace)
