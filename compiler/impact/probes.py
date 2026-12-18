"""Finite behavior witnesses. Expected values do not use inspect or the call graph."""
import os
import re
import signal
import subprocess as sp
import tempfile
from pathlib import Path

from nova01 import Compiler

CHAIN = ("leaf", "relay", "top")
MAX = 2**64 - 1


def probes(name, after):
    """Yield function, input label, C expression and expected observation."""
    yield "stable", "-", "fn_stable()", 41
    if name in ("tariff", "invoice"):
        for n in (0, 3, 9, 10, MAX):
            old = 5 if n < 10 else 0
            new = 7 if after and n < 10 else old
            shared = new if name == "tariff" else old
            for fn, expected in (("rate", shared), ("invoice", n+new), ("quote", n+new),
                                 ("refund", shared)):
                yield fn, str(n), f"fn_{fn}(UINT64_C({n}))", expected
        yield "prepaid", "-", "fn_prepaid()", 0
        return
    for fn in CHAIN:
        call = "fn_" + fn
        if name == "read":
            yield fn, "2,9", call+"(&a,&b)", 9 if after else 2
        elif name == "origin":
            yield fn, "2,2", f"identity({call}(&a,&b),&a,&b)", 2 if after else 1
        elif name == "write":
            yield fn, "[2]", f"(result={call}(&xs),result*100+data[0])", 109 if after else 102
        elif name == "priority":
            yield fn, "1,2", call+"(1,2)", 5
            yield fn, "max,0", call+"(SIZE_MAX,0)", (
                "3:13: Nova trap: zero divisor" if after else "3:13: Nova trap: overflow")
        elif name == "layout":
            yield fn, "-", call+"()", 1
        elif name in ("capacity", "comment"):
            yield fn, "7", call+"(7)", 7
        else:
            assert name in ("neutral", "rename", "overflow")
            yield fn, "0", call+"(0)", int(after and name == "overflow")
            yield fn, "max", call+"(SIZE_MAX)", (
                "3:12: Nova trap: overflow" if after and name == "overflow" else MAX)


def observe(name, src, after, cap=2, compact=True):
    code = Compiler(src, compact=compact).build(True)
    cases = list(probes(name, after))
    setup = ""
    if name == "read":
        setup = "S_Item a={2}, b={9};"
    elif name == "origin":
        code += """
static int identity(S_Item *r, S_Item *a, S_Item *b) {
    return r==a ? 1 : r==b ? 2 : 0;
}
"""
        setup = "S_Item a={2}, b={2};"
    elif name == "write":
        setup = "size_t data[]={2}; Array_0_usize xs={.len=1,.data=data}; size_t result;"
    elif name == "layout":
        # Derive the actual C types from the emitted declarations, independently
        # of compact_store. No user-authored files are compiled by compare.py.
        link, = re.findall(r"^(\w+) v_h=", code, re.M)
        store, = re.findall(r"^(\w+) v_tasks=", code, re.M)
        cases += [("link", link, f"sizeof({link})", None),
                  ("slot", store, f"sizeof(Slot_{store})", None)]
    cases_c = "\n".join(f"case {i}: out=(uint64_t)({expr}); break;"
                         for i, (_, _, expr, _) in enumerate(cases))
    driver = f"""
#include <inttypes.h>
int main(int argc, char **argv){{
    if(argc!=2) return 1;
    {setup}
    uint64_t out;
    switch(atoi(argv[1])){{
        {cases_c}
        default: return 1;
    }}
    printf("%" PRIu64 "\\n",out);
    return 0;
}}
"""
    flags = []
    if os.getenv("LANE_SANITIZE"):
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "probe"
        sp.run(["cc", "-std=c11", "-O2", *flags, f"-DNOVA_CAP={cap}", "-x", "c",
                "-", "-o", exe], input=code+driver, text=True, check=True)
        for i, (fn, label, expr, expected) in enumerate(cases):
            if name == "capacity" and cap == 1 and after and fn != "stable":
                expected = "5:5: Nova trap: stack capacity"
            r = sp.run([exe, str(i)], capture_output=True, timeout=5, cwd=d)
            if isinstance(expected, str):
                wanted = (-signal.SIGABRT, b"", (expected+"\n").encode())
            else:
                if expected is None:
                    expected = int(r.stdout)
                    assert expected > 0
                wanted = (0, f"{expected}\n".encode(), b"")
            actual = r.returncode, r.stdout, r.stderr
            assert actual == wanted, (name, fn, label, actual, wanted)
            yield fn, label, r.returncode, str(expected)
