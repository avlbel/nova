"""Static control for the two reads in the six archived Wallet batch units only."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

WORD = Path(__file__).resolve().parent.parent/"word"
sys.path.insert(0,str(WORD))
import word_meter as w

if not __debug__:
    raise SystemExit("keep assertions")

GUARD = """S_Wallet fn_batch(size_t v_initial, size_t v_count, Array_0_usize * v_events) {
if (v_count != 0 && v_count > v_events->len / 2) return stride_slow_batch(v_initial, v_count, v_events);
"""
CALL = "slot_apply_event(&v_state,t497,t498);"
READS = """size_t t487 = v_i;

size_t t488 = ((size_t)UINT64_C(2)) * t487;
size_t t489 = t488;
size_t t490 = (*v_events).data[t489];
size_t v_op=t490;
_Static_assert(UINT64_C(2)<=SIZE_MAX,"usize literal");
size_t t491 = v_i;

size_t t492 = ((size_t)UINT64_C(2)) * t491;
_Static_assert(UINT64_C(1)<=SIZE_MAX,"usize literal");

size_t t493 = t492 + ((size_t)UINT64_C(1));
size_t t494 = t493;
size_t t495 = (*v_events).data[t494];
size_t v_amount=t495;
size_t t497 = v_op;
size_t t498 = v_amount;
"""
# Keep the compile-time checks and sequence the loads before the original call.
DIRECT = """size_t t497 = (*v_events).data[2*v_i];
_Static_assert(UINT64_C(2)<=SIZE_MAX,"usize literal");
_Static_assert(UINT64_C(1)<=SIZE_MAX,"usize literal");
size_t t498 = (*v_events).data[2*v_i+1];
"""
# Offsets observed in the archived fn_batch disassembly. Report the same
# positions in both objects, independently of the full instruction comparison.
SITES = {"gcc": (0x5b,0x142,0x145,0x4ac),
         "clang": (0x4de,0x58e,0x5a0,0x5a4,0x977,0xa6f)}


def archived(cc):
    rows = {}
    for line in (WORD/"checks"/f"batch-{cc}.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["name"]=="word":
            b = row["block"]
            assert row["cc"]==cc and row["task"]=="batch" and b not in rows
            rows[b] = row
    assert set(rows)==set(range(6))
    return rows


def inspect(root,cc,code):
    raw = code.encode()
    obj,_ = w.m.p.build_cost.compile_object(root,cc,raw)
    path = root/"solution.o"

    def read(*args):
        return sp.check_output(["objdump",*args,path],text=True,env=dict(os.environ,LC_ALL="C"))

    sizes,_,names = w.m.tr.sections(read("-t"))
    key = names["fn_batch"]
    ops = w.m.tr.instructions(read("-drw","--no-show-raw-insn"),sizes)[key]
    sample = [[hex(pos),op,args] for pos,op,args in ops if pos in SITES[cc]]
    info = dict(source=w.m.p.speed.digest(raw),object=obj,
                owner_bytes=sizes[key],instructions=len(ops),sample=sample)
    return info,path.read_bytes(),ops


def compare(root,cc,b,code,ref):
    assert w.m.p.speed.digest(code.encode())==ref["source"], (cc,b)
    assert code.count(GUARD)==code.count(READS+CALL)==1
    assert code.index(GUARD)<code.index(READS+CALL)
    word,original,ops = inspect(root,cc,code)
    assert word["object"]==ref["object"] and word["owner_bytes"]==ref["owner_bytes"], (cc,b)
    assert len(word["sample"])==len(SITES[cc])
    changed = code.replace(READS+CALL,DIRECT+CALL)
    direct,modified,other = inspect(root,cc,changed)
    return dict(task="batch",cc=cc,block=b,word=word,direct=direct,
                same_object=original==modified,same_instructions=ops==other)


if __name__=="__main__":
    files = w.m.p.speed.inputs()
    units = [w.source("batch",files,b,"word")[0] for b in range(6)]
    with TemporaryDirectory() as work:
        for cc in w.CC:
            refs = archived(cc)
            for b,code in enumerate(units):
                row = compare(Path(work),cc,b,code,refs[b])
                print(json.dumps(row,sort_keys=True),flush=True)
