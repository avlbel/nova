"""Small parser fixtures followed by checks of the archived Wallet traces."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from trace import analyze, bc, sections, study


def examples():
    # The disassembler's apparent label is neither authoritative nor unique.
    syms = """00 g F .text 05 before
05 g F .text 0a trial
0f g F .text 15 fn_owner
24 l F .text 05 slot_run
29 l F .text 05 slot_set.isra.0.constprop.1
2e l F .text 05 slot_get.part.0
2e l F .text 05 fn_get.part.0
0f l F .text.unlikely 0a another"""
    dump = """Disassembly of section .text:
 0: call 5 <trial> 1: R_X86_64_PLT32 fn_bad-0x4
 5: call a <trial+0x5> 6: R_X86_64_PLT32 fn_owner-0x4
 a: jmp 5 <trial>
 f: call 14 <fn_owner+0x5> 10: R_X86_64_PLT32 fn_get-0x4
14: call 29 <slot_set.isra.0.constprop.1>
19: call 2e <fn_get.part.0>
1e: call *%rax
20: jmp *%rcx
22: jmp 24 <slot_run>
24: ret
29: ret
2e: ret
Disassembly of section .text.unlikely:
 f: call 14 <another+0x5> 10: R_X86_64_PLT32 fn_bad-0x4"""
    sig = dict(fn_bad="other", fn_owner="other", fn_get="value", slot_run="slot",
               slot_set="slot", slot_get="slot")
    graph = analyze(syms,dump,sig,"fn_owner")
    assert graph["trial"] == [(0,"call","other","fn_owner")]
    assert graph["fn_owner"] == [
        (0,"call","value","fn_get"),
        (5,"call","slot_clone","slot_set.isra.0.constprop.1"),
        (10,"call","alias","fn_get.part.0|slot_get.part.0"),
        (15,"call","indirect","*"),
        (17,"jmp","indirect","*"),
        (19,"jmp","slot","slot_run")]
    assert "another" not in graph and "before" not in graph and "slot_run" in graph
    for bad in ["06 g F .text 02 overlaps", "2e g F .text 07 different_size"]:
        try:
            sections(syms + "\n" + bad)
        except AssertionError:
            pass
        else:
            raise AssertionError(bad)


def summary(path, checks):
    known = bc.checks(checks)
    groups = {}
    for task, cc, b, arm, sha, edges in map(json.loads, path.read_bytes().splitlines()):
        assert known.pop((task,cc,b,arm))["object"] == sha
        loop = "fn_"+task
        assert [x[1:] for x in edges["trial"]] == [["call","other",loop]]
        sites = Counter()
        for src, body in edges.items():
            assert [x[0] for x in body] == sorted(set(x[0] for x in body))
            for _, op, kind, dst in body:
                if kind == "helper":
                    continue
                assert kind in ("slot","value","slot_clone","value_clone","alias","indirect","other")
                if kind == "indirect":
                    assert op == "jmp" and dst == "*"
                if op != "call":
                    assert op == "jmp" and kind in ("indirect","slot")
                sites[src,op,kind,dst] += 1
        # Six edits must match even by name, ignoring offsets and helper calls.
        assert groups.setdefault((task,cc,arm), sites) == sites
    assert not known
    print("task\tcc\tarm\towner_value\towner_slot\tvalue_call\tslot_call\tslot_jmp"
          "\tvalue_clone\tslot_clone\talias\tindirect")
    for (task, cc, arm), sites in sorted(groups.items()):
        c = Counter()
        for (src, op, kind, dst), n in sites.items():
            if src == "fn_"+task:
                c["owner_"+kind] += n
            c[kind+"_"+op] += n
            c[kind] += n
        print(task, cc, arm, c["owner_value"], c["owner_slot"], c["value_call"],
              c["slot_call"], c["slot_jmp"], c["value_clone"], c["slot_clone"],
              c["alias"], c["indirect"], sep="\t")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("checks", type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    examples()
    with study():
        summary(opt.path, opt.checks)
