"""Re-use each independent model with a *pair* of implementations at a time."""
from argparse import ArgumentParser
from functools import partial
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch

import local_scan
import correctness as previous


def check_scan(old, new, *, mode):
    """Derive the entire allowed delta from the old text, independently of the IR."""
    if mode == "mask":
        return check_mask(old, new)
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


check_mask = previous.check_scan


def experiment(mode):
    return patch.multiple(previous, candidate=local_scan, MODES=("window", mode),
                          check_scan=partial(check_scan, mode=mode))


def verify(mode, static):
    print("window vs", mode, flush=True)
    with experiment(mode):
        previous.static()
        if static:
            return
        with TemporaryDirectory() as work:
            for san in (False, True):
                for cc in ("gcc", "clang"):
                    previous.radix(Path(work), cc, san)
                previous.d130(Path(work), san)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--static", action="store_true")
    p.add_argument("--mode", choices=local_scan.MODES[1:])
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    for mode in ([args.mode] if args.mode else local_scan.MODES[1:]):
        verify(mode, args.static)
