"""Count rejected pairs only in the proven closed prefix. No change to the ABI."""
from contextlib import contextmanager
import re

import check_prefix
from local_scan import candidate


def misses(data, take, count, groups):
    # 0 <= nv_misses <= nv_stop <= nv_pairs < min(R) <= 2**30.
    # Subtract from nv_stop, not from nv_pairs: the suffix already contributed.
    return [
        "int32_t nv_misses=0;",
        "for (size_t nv_i=0;nv_i<nv_stop;++nv_i) {",
        f"const int32_t nv_take=({take});",
        "nv_misses+=1-nv_take;",
        *(f"nv_total_{i}+=({data}[nv_i].f_{g.field} & -nv_take);"
          for i, g in enumerate(groups)),
        "}",
        f"{count}+=nv_stop-(size_t)nv_misses;",
    ]


@contextmanager
def compiler(mode):
    if mode == "window":
        yield
    elif mode == "miss":
        with candidate.closed_prefix(misses):
            yield
    else:
        raise ValueError(mode)


def check_scan(old, new):
    # Undo exactly the declaration, update and final addition. Then compare
    # every byte, including the independent derivation of the local scan.
    lines = new.splitlines(keepends=True)
    index, = [i for i, line in enumerate(lines) if line == "int32_t nv_misses=0;\n"]
    assert lines[index+3] == "nv_misses+=1-nv_take;\n"
    end = lines.index("}\n", index) + 1
    add = re.fullmatch(r"(v_\w+)\+=nv_stop-\(size_t\)nv_misses;\n", lines[end])
    assert add
    lines[index] = "int32_t nv_hits=0;\n"
    lines[index+3] = "nv_hits+=nv_take;\n"
    lines[end] = f"{add[1]}+=(size_t)nv_hits;\n"
    check_prefix.check_scan(old, "".join(lines), mode="local")
