"""Single-threaded alternative emission for the closed digit scan only."""
from contextlib import contextmanager
from functools import partial
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[1]))
import ir01
sys.path.insert(0,str(Path(ir01.__file__).resolve().parent / "versus_c/decimal"))
import compare
import digits01


@contextmanager
def closed_prefix(emit):
    # Bind the original lower before patching it. Only this process runs the trial.
    with patch.object(digits01, "lower", partial(digits01.lower, _closed_scan=emit)):
        yield


@contextmanager
def compiler(mode):
    if mode=="window":
        yield
    else:
        assert mode=="mask"
        with closed_prefix(mask_prefix):
            yield


def mask_prefix(data, take, count, groups):
    return [
        "for (size_t nv_i=0;nv_i<nv_stop;++nv_i) {",
        f"const int32_t nv_take=({take});",
        f"{count}+=(size_t)nv_take;",
        *(f"nv_total_{i}+=({data}[nv_i].f_{g.field} & -nv_take);"
          for i, g in enumerate(groups)),
        "}",
    ]
