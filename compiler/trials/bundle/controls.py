"""No execution for expression controls, optional file and transport probes via --kit."""
import argparse
from pathlib import Path
import subprocess as sp
import tempfile

from cases import TASKS, RULES, draft, assignments, BOUND, checked_kit
from terminal import DENIED, allowed, batch, complete, patch, phase, response, single


def local():
    for task in TASKS:
        for predicate in RULES[task]:
            assert allowed(task,"P",predicate)
        assert not allowed(task,"P","cur || prev")
        for code in ("aY=0;aY=0", "aY=0\nbY=0", "zW="+BOUND, "aW=true",
                     "aP=cur==limit || break", "aN=0", "aU=xs[0]", "aY=return 1",
                     "aN=1;}", "aN=1;#"):
            try:
                patch(task, list(range(8)), code)
            except ValueError:
                continue
            raise AssertionError(code)
    for name, setup in assignments().items():
        task = setup["order"][0]
        log = [{"args":["card"],"text":"..."}]
        assert phase(log, ["check", "all"], setup) == ("check" if setup["series"] else "deny")
        assert phase(log, ["read","a","a"], setup) == "deny"
        assert phase(log, ["check",""], setup) == "deny"
        assert phase(log, ["check","ab"], setup) == "deny"
        assert phase(log, ["final","same"], setup) == "deny"
        for _ in range(2):
            assert phase(log, ["read",*"abcdefgh"], setup) == "read"
            log.append(dict(args=["read",*"abcdefgh"], text="..."))
        assert phase(log, ["read","a"], setup) == "deny"
        assert response(None,task,setup,log,["read","a"]) == DENIED
        log += [dict(args=["check","a"],text="...")]*16
        assert phase(log, ["check","b"],setup) == "deny"


def probe(kit):
    checked_kit(kit)
    for task in TASKS:
        code = complete(draft(task), task)
        single_reply = [single(kit,t) for t in code]
        assert any(r!="0" for r in single_reply)
        for setup in assignments().values():
            ordered = setup["keys"][task]
            replies = batch(kit, [code[i] for i in ordered])
            assert replies == [single_reply[i] for i in ordered]
        assert batch(kit,code*2) == single_reply*2
        assert batch(kit,[""]) == [single(kit,"")] and single(kit,"")!="0"
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            file = folder/"a"
            file.write_text(code[0])
            p = sp.run([kit/"check-series", file, folder, folder/"absent", file],
                       timeout=10, capture_output=True)
            assert p.returncode==1 and not p.stderr
            assert p.stdout.decode().splitlines() == [single_reply[0],"1","1",single_reply[0]]
            for count in (0,17):
                p = sp.run([kit/"check-series", *([file]*count)], timeout=10, capture_output=True)
                assert p.returncode==2 and not p.stdout and b"arguments" in p.stderr


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    local()
    if args.kit:
        probe(args.kit)
    print("verified controls")
