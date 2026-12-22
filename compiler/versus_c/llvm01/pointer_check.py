"""Both workloads on exactly sized inputs, D123 failure and field matrix."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from pointer_time import VECTORS, sources, vec, sc
import vector_check as base
from ir01 import optimize

CROSS_DRIVER = base.EXACT.replace(
    "{x,(int32_t)j}", "{x,x==INT32_MIN ? INT32_MAX : INT32_MIN}"
).replace("p[j-1].f_id!=x", "p[j-1].f_stock>x")


def audit():
    for cross in (False, True):
        source = sources(cross)["joined"]
        before, _ = sc.generate(source, "guardless")
        native = optimize(source, select=True, prove_count=True, compact=True)[0].build(
            True
        )
        assert before == native
        versions = {v: vec.emit(source, v)[0] for v in VECTORS}
        assert versions["local"] == versions["local_flag"]
        assert versions["plain"] == versions["flag"]
        for v, code in versions.items():
            assert (
                code.split("nova_select_n", 1)[1].split("} else {", 1)[1]
                == before.split("nova_select_n", 1)[1].split("} else {", 1)[1]
            )
            assert code.count("#pragma omp") == int(v in ("pointer", "omp"))
            assert ("const nv_base=" in code) == (
                v in ("local", "local_flag", "pointer")
            )
        print("cross", cross, "stock and fallback matched", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    audit()
    base.layouts(VECTORS)
    with TemporaryDirectory() as work:
        tmp = Path(work)
        base.exact(tmp, args.sanitize, VECTORS)
        base.exact(tmp, args.sanitize, VECTORS, sources(True)["joined"], CROSS_DRIVER)
        base.checks.verify(tmp, base.emit, VECTORS, args.sanitize, vec.flags)
