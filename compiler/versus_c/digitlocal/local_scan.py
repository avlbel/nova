"""Experimental emission for the guarded, closed prefix. One context per process."""
from contextlib import contextmanager
from functools import partial
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "digitmask"))
import candidate
from candidate import compare, digits01

MODES = ("window", "mask", "local", "branch")


def narrow(data, take, count, groups, *, masked):
    # Both scans visit disjoint parts of the same nv_pairs < min(R) <= 2**30.
    # After j iterations nv_hits <= j. It cannot wrap, even with all pairs taken.
    if masked:
        body = [
            f"const int32_t nv_take=({take});",
            "nv_hits+=nv_take;",
            *(f"nv_total_{i}+=({data}[nv_i].f_{g.field} & -nv_take);"
              for i, g in enumerate(groups)),
        ]
    else:
        body = [
            f"if ({take}) {{",
            "++nv_hits;",
            *(f"nv_total_{i}+={data}[nv_i].f_{g.field};" for i, g in enumerate(groups)),
            "}",
        ]
    return [
        "int32_t nv_hits=0;",
        "for (size_t nv_i=0;nv_i<nv_stop;++nv_i) {",
        *body,
        "}",
        f"{count}+=(size_t)nv_hits;",
    ]


@contextmanager
def compiler(mode):
    if mode in ("mask", "window"):
        with candidate.compiler(mode):
            yield
        return
    if mode not in ("local", "branch"):
        raise ValueError(mode)
    scan = partial(narrow, masked=mode == "local")
    with patch.object(digits01, "lower", partial(candidate.lower, closed_scan=scan)):
        yield
