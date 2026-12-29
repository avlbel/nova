"""Verify direct calls from scan and its adapter in the actual measured objects."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from duration import HERE, CC, NOVA, checked, compile_nova, check_object

spec = importlib.util.spec_from_file_location("wallet_trace", HERE.parent/"passing"/"trace.py")
trace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trace)


def signatures(code):
    result = {}
    for key,args in trace.SIG.findall(code):
        first = args.split(",")[0]
        if first.startswith("S_Stats v_"):
            result[key] = "value"
        elif first == "S_Stats *slot":
            result[key] = "slot"
        else:
            assert "S_Stats" not in args and key in ("fn_scan","fn_start")
            result[key] = "other"
    assert result["fn_step"] == "value"
    return result


def inspect(root, cc, name, text, ref):
    stats,_ = compile_nova(root,cc,text)
    check_object(stats,ref)
    def dump(*args):
        return sp.check_output(["objdump", *args, root/"solution.o"], text=True,
                               env=dict(os.environ,LC_ALL="C"))
    edges = trace.analyze(dump("-t"),dump("-drw","--no-show-raw-insn"),
                          signatures(text),"fn_scan",adapter="profile")
    return dict(cc=cc,name=name,object=stats["object"],edges=edges)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    raw, refs = checked()
    with TemporaryDirectory() as work:
        for cc in CC:
            for n in NOVA:
                print(json.dumps(inspect(Path(work),cc,n,raw[n],refs[cc,n]),sort_keys=True))
