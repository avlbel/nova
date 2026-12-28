"""Audit the entire C delta independently from the typed IR and generator."""
import re

import setup_open
from check_prefix import check_scan as check_local


def check_scan(old, new, *, mode="defer"):
    if mode == "local":
        return check_local(old, new, mode=mode)
    assert mode == "defer"
    # Replace the prefix in the original window only. Its exact old closed
    # arm is also used to check the count, predicate and masked totals.
    before, rest = old.split("\nif (nv_a_0+1<nv_b_0")
    start, body = rest.split("\nfor (size_t nv_i=0;nv_i<nv_stop;++nv_i) {\n", 1)
    opened, closed = body.split("\n}\n}\n} else {\nfor (size_t nv_i=0;nv_i<nv_stop;++nv_i) {\n", 1)
    common, after = closed.split("\n}\n}\n}\n", 1)
    assert opened.startswith(common+"\n")
    predicate, inc, *totals = common.splitlines()
    updates = opened[len(common)+1:].splitlines()
    assert totals and len(updates) == len(totals)
    head, tail = before+"\n", after
    assert new.startswith(head) and new.endswith(tail)
    middle = new[len(head):-len(tail)]
    local, suffix = middle.split("\nconst int64_t nv_value_0=")
    wrapper = old.split("} else {\nfor (size_t nv_i=0;nv_i<nv_stop;++nv_i) {\n")[0]
    check_local(old, wrapper+"} else {\n"+local+"\n}\n"+tail, mode="local")
    tests, subtract, sign, lines = [], [], [], []
    for i, (total, update) in enumerate(zip(totals, updates, strict=True)):
        value = re.fullmatch(rf"nv_total_{i}\+=(v_\w+->data\[nv_i\]\.f_\w+);", total)[1]
        low, r = re.fullmatch(r"(v_\w+)=\(\1\+"+re.escape(value)+r"%(\d+)\)%\2;", update).groups()
        v, z = f"nv_value_{i}", f"nv_z_{i}"
        lines += [f"const int64_t {v}=(int64_t)((uint64_t)nv_total_{i}&{int(r)-1});",
                  f"int64_t {z}=(nv_a_{i}<{v} && {v}<nv_b_{i})?{v}-nv_delta_{i}:0;"]
        tests.append(f"(0<{z} && {z}<{r})")
        subtract.append(f"if {tests[-1]} {z}-={value}%{r};")
        sign.append(f"{low}={z}>={r}?-1:0;")
    lines += ["size_t nv_back=nv_stop;", "while (nv_back && ("+" || ".join(tests)+")) {",
              "const size_t nv_i=--nv_back;", predicate, *subtract, "}", "}", *sign]
    assert "const int64_t nv_value_0="+suffix == "\n".join(lines)+"\n"
