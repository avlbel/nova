"""Cross-check read-only summaries on the actual library modules, with no build products."""
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from wallet_lab import COMPILER
from native_loop import inputs, module, TASKS

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    expected = {"batch":["count","events","initial"],"generate":["count","seed"]}
    with TemporaryDirectory() as work:
        for block,raw in sorted(inputs().items()):
            for name in TASKS:
                path = Path(work)/(name+".nova")
                path.write_text(module(name,raw))
                p=sp.run(["python3","-BS",COMPILER/"nova01.py","--library","--inspect",path],
                         capture_output=True,timeout=20,check=True)
                assert not p.stderr
                effect = json.loads(p.stdout)[name]
                assert effect["reads"]==expected[name]
                assert not effect["writes"] and not effect["unknown_effects"]
                assert not effect["returns_ref_from"] and not effect["placement"]
                assert effect["may_trap"]
                print(json.dumps([block,name,effect],sort_keys=True))
