"""Alternative prefix in the standalone experiment. One context per process."""
from contextlib import contextmanager
from unittest.mock import patch

import setup_open
from local_scan import candidate, compare, compiler as local_compiler, narrow

MODES = ("window", "local", "defer")


def defer(scan, closed_scan):
    assert closed_scan is None
    lines = narrow(scan.data, scan.take, scan.count, scan.groups, masked=True)
    pending = []
    steps = []
    signs = []
    for i, g in enumerate(scan.groups):
        v, z = f"nv_value_{i}", f"nv_z_{i}"
        r = g.radix
        lines.extend((
            f"const int64_t {v}=(int64_t)((uint64_t)nv_total_{i}&{r-1});",
            f"int64_t {z}=(nv_a_{i}<{v} && {v}<nv_b_{i})?{v}-nv_delta_{i}:0;",
        ))
        active = f"(0<{z} && {z}<{r})"
        pending.append(active)
        steps.append(f"if {active} {z}-={scan.data}[nv_i].f_{g.field}%{r};")
        # Only the sign is used by the shared finalization when a < v < b.
        signs.append(f"v_{g.low}={z}>={r}?-1:0;")
    return [
        *lines,
        "size_t nv_back=nv_stop;",
        f"while (nv_back && ({' || '.join(pending)})) {{",
        "const size_t nv_i=--nv_back;",
        f"if ({scan.take}) {{",
        *steps,
        "}",
        "}",
        *signs,
    ]


@contextmanager
def compiler(mode):
    if mode == "defer":
        with patch.object(candidate.digits01._Prefix, "emit", defer):
            yield
    elif mode in MODES:
        with local_compiler(mode):
            yield
    else:
        raise ValueError(mode)
