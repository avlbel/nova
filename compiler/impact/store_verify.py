"""Cross the Store report with C sizeof and controlled test fixtures only."""

import argparse
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from store_delta import Compiler, report
from samples import examples

HERE = Path(__file__).resolve().parents[1]


def cases():
    for src, scheme in zip(examples()["layout"], ("Index", "Full"), strict=True):
        yield src, "leaf", "tasks", "Task", scheme
    for path, variable, entity, scheme in (
        ("queue/entity/access/bind1", "jobs", "Job", "Local"),
        ("generalization/tree", "tree", "Branch", "Dense"),
        ("generalization/world", "world", "Actor", "Birth"),
        ("generalization/cache", "cache", "Entry", "Birth48"),
    ):
        yield (HERE / (path + ".nova")).read_text(), "run", variable, entity, scheme


def verify(cc, work):
    for text, name, variable, entity, scheme in cases():
        comp = Compiler(text)
        code = comp.build(True)
        (info,) = report(comp, code, cc)[name]
        assert info["selected"]["layout"] == scheme
        # Take the actual Store variable type in each generated function body.
        ordinary = "Store_0_" + entity
        emitted = re.findall(r"^(\w+) v_" + variable + "=", code, re.M)
        assert emitted
        slot = "Slot_" + emitted[-1]
        if name == "leaf":
            (link,) = re.findall(r"^(\w+) v_h=", code, re.M)
        else:
            link = "NIndex" if scheme == "Dense" else "NLocalLink"
        test = [(link, slot, info["selected"])]
        if len(emitted) > 1:
            assert emitted == [ordinary, scheme + "_" + ordinary]
            test.append(("NLink", "Slot_" + ordinary, info["fallback"]))
        else:
            assert "fallback" not in info
        lines = ["#include <stdio.h>", "int main(void){"]
        for a, b, entry in test:
            assert (a, b) == (entry["link"], entry["slot"])
            lines.append(f'printf("%zu %zu\\n",sizeof({a}),sizeof({b}));')
        if name == "leaf":
            lines.append("if (fn_leaf()!=1) return 1;")
        lines.append("return 0;}")
        exe = work / "probe"
        sp.run(
            [cc, "-std=c11", "-O2", "-DNOVA_CAP=8", "-x", "c", "-", "-o", exe],
            input=code + "\n" + "\n".join(lines),
            text=True,
            check=True,
            timeout=60,
        )
        output = sp.check_output([exe], text=True, timeout=10)
        values = [tuple(map(int, row.split())) for row in output.splitlines()]
        assert values == [(e["link_bytes"], e["slot_bytes"]) for _, _, e in test]
        print(cc, scheme, *values)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", choices=("gcc", "clang"), required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        verify(args.cc, Path(work))
