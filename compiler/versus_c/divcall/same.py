"""Reissue trusted archived sources against the previous ordinary emitter."""
from collections import Counter
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import importlib.util

from lower import Compiler, Error, Prepared, MODES

BEFORE = "8752691b77b8a9f67bdbc8e2722d79eff0bf0f57"
ROOT = Path(__file__).resolve().parents[3]


def git(*args):
    return sp.check_output(["git",*args],cwd=ROOT)


def archived(folder):
    for name in ("compiler01.py","runtime01.h","strings01.h","writer01.h","scan01.h"):
        (folder/name).write_bytes(git("show",BEFORE+":compiler/"+name))
    spec = importlib.util.spec_from_file_location("ordinary_before",folder/"compiler01.py")
    old = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = old
    spec.loader.exec_module(old)
    return old.Compiler


def corpus():
    listing = git("ls-tree","-r","--name-only",BEFORE,"--","compiler").decode().splitlines()
    assert sum(p.endswith(".nova") for p in listing)==143
    for path in listing:
        if path.endswith(".nova"):
            yield path,git("show",BEFORE+":"+path).decode()
    for path in ("reference.json","programs.json"):
        data=json.loads(git("show",BEFORE+":compiler/trials/borrowlines/"+path))
        for t in ("E","R"):
            for i,program in enumerate(data[t]):
                for j,s in enumerate(program):
                    yield f"{path}/{t}/{i}/{j}",s


def issue(compiler,text):
    try:
        instance = compiler(text)
        code = instance.build(True)
    except Error as e:
        return (e.code,e.pos,str(e)),None,None
    return code,instance.info,instance


def main():
    counts = Counter()
    with TemporaryDirectory() as work:
        old = archived(Path(work))
        for path,text in corpus():
            original = issue(old,text)
            checked = issue(Compiler,text)
            assert checked[:2]==original[:2],path
            counts["error" if checked[2] is None else "ok"] += 1
            for mode in MODES[1:]:
                code,info,out = issue(lambda t:Prepared(t,mode),text)
                assert info==checked[1],(mode,path)
                if out is None or not out.copies:
                    assert code==checked[0],(mode,path)
                else:
                    counts[mode]+=1
                    assert out.lanes==checked[2].lanes and out.serial==checked[2].serial
                    for k,entry in out.decisions.items():
                        if not entry["applied"]:
                            assert out.done[k]==checked[2].done[k]
            if path.startswith(("reference.json/","programs.json/")):
                assert out and out.copies==1
    print(dict(counts))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
