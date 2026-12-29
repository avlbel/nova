"""Rebuild guarded units and call the historical public simulate, without the trial adapter."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from protocol import FAST, CC, build_cost, speed, study, texts


def other_entries():
    old = build_cost.old
    raw = texts()
    with TemporaryDirectory() as work:
        root = Path(work)
        for cc in CC:
            old.caller(root,cc)
            for block in range(6):
                expected = old.sim_expected(block)
                for n in FAST:
                    text = raw[block,n]
                    base = raw[block,n.removesuffix("_fast")]
                    start,tail = base.split("S_Wallet fn_batch(")
                    # Compare all definitions outside the replaced body, including the adapter.
                    assert text.startswith(start+"static S_Wallet stride_slow_batch("+tail.rsplit("\n}\n\nvoid trial",1)[0]+"\n}\n")
                    assert text.endswith("\n}\n\nvoid trial"+tail.rsplit("\n}\n\nvoid trial",1)[1])
                    obj,_ = old.compile_object(root,cc,text.encode())
                    old.tool(root,cc,"simulate.o","solution.o","-o","simulate","-lm","-ldl","-pthread")
                    assert old.tool(root,"./simulate")==expected
                    print(json.dumps([cc,block,n,obj,speed.digest(expected)]),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with study():
        other_entries()
