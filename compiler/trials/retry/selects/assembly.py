"""Static evidence for fn_scan in unchanged release objects, not a dynamic branch count."""
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from select_trial import base, old, prev, study, NOVA


def inspect(wd,cc,name,text,ref):
    data,_ = old.compile_nova(wd,cc,text)
    assert all(data[k]==ref[k] for k in ("exports","text","object"))
    asm = old.run(wd,"objdump","-d","--no-show-raw-insn","--disassemble=fn_scan","solution.o")
    assert asm.count("<fn_scan>:")==1
    ops = re.findall(r"^\s*[0-9a-f]+:\s+([a-z0-9]+)\s",asm,re.M)
    assert ops
    jumps = Counter(op for op in ops if op.startswith("j") and op!="jmp")
    moves = Counter(op for op in ops if op.startswith(("cmov","set")))
    return dict(cc=cc,name=name,object=data["object"],text=data["text"],conditional=sum(jumps.values()),
                jumps=jumps,selects=moves,calls=ops.count("call"))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with study(),prev.study(),TemporaryDirectory() as work:
        raw,refs = prev.checked()
        for cc in base.CC:
            for n in NOVA:
                print(json.dumps(inspect(Path(work),cc,n,raw[n],refs[cc,n]),sort_keys=True))
