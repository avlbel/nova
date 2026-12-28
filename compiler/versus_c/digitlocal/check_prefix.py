"""Isolate the emitted-code check from the measurement and LLVM drivers."""
import re


def check_scan(old, new, *, mode):
    """Derive the entire allowed delta from the old text, independently of the IR."""
    assert mode in ("local", "branch")
    loop = "for (size_t nv_i=0;nv_i<nv_stop;++nv_i) {\n"
    prefix, rest = old.split("} else {\n" + loop)
    body, tail = rest.split("\n}\n}\n}", 1)
    test, inc, *adds = body.splitlines()
    counter = re.fullmatch(r"\+\+(v_\w+);", inc)[1]
    assert adds
    if mode == "local":
        take = re.fullmatch(r"if \((.*)\) \{", test)[1]
        want = [f"const int32_t nv_take=({take});", "nv_hits+=nv_take;"]
        for i, add in enumerate(adds):
            word = re.fullmatch(rf"nv_total_{i}\+=(v_\w+->data\[nv_i\]\.f_\w+);", add)[1]
            want.append(f"nv_total_{i}+=({word} & -nv_take);")
    else:
        want = [test, "++nv_hits;", *adds, "}"]
    assert new == (prefix + "} else {\nint32_t nv_hits=0;\n" + loop
                   + "\n".join(want) + "\n}\n" + counter + "+=(size_t)nv_hits;\n}" + tail)
