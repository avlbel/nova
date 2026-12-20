"""Make the existing driver contract visible at the C interface only."""

from functools import partial
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from trials.repair.native import FLAGS
from versus_c.pipeline.join import Joined
from versus_c.pipeline.measure import (
    BRIDGE,
    Case,
    Study,
    HERE,
    TASKS,
    Kernel,
    source,
    manual,
    verify,
    samples,
)
from versus_c.pipeline.proofs import typed, ForceSplit


def bridge(inputs, outputs):
    header = "void batch(size_t len, size_t *a, size_t *out)"
    assert BRIDGE.count(header) == 1
    x, y = ("restrict " if flag else "" for flag in (inputs, outputs))
    return BRIDGE.replace(header, f"void batch(size_t len, size_t *{x}a, size_t *{y}out)")


BOTH = bridge(True, True)
MODES = {
    "base": (Compiler, BRIDGE),
    "proof": (ForceSplit, BRIDGE),
    "proof_r": (ForceSplit, BOTH),
    "joined": (Joined, BRIDGE),
    "input": (Joined, bridge(True, False)),
    "output": (Joined, bridge(False, True)),
    "both": (Joined, BOTH),
}


class Binding(Kernel):
    def generate(self):
        cls, suffix = MODES[self.mode]
        return cls(self.text).build(True) + suffix


def suite():
    cases = {}
    for task in TASKS:
        ref = manual(task)
        assert ref.count("restrict ") == 2
        apps = {
            "c": Kernel(ref, "c"),
            "plain": Kernel(ref.replace("restrict ", ""), "plain"),
            **{
                mode: Binding(source(task) if mode == "base" else typed(task), mode)
                for mode in MODES
            },
        }
        pairs = (
            ("c", "c"),
            ("c", "plain"),
            ("c", "joined"),
            ("c", "both"),
            ("base", "both"),
            ("proof", "proof_r"),
            ("proof_r", "both"),
            ("joined", "input"),
            ("joined", "output"),
            ("joined", "both"),
        )
        cases[task] = Case(apps, samples(task, 201214, 4096), pairs, partial(verify, task))
    return Study(cases, 201214, 40)


def diagnostics():
    # Keep GCC internal diagnostics separate from the timed release builds.
    for task, case in suite().cases.items():
        for key in ("c", "plain", "joined", "input", "output", "both"):
            code = case.kernels[key].generate()
            for extra in (False, True) if key == "joined" else (False,):
                with tempfile.TemporaryDirectory() as work:
                    args = ["--param=vect-max-version-for-alias-checks=32"] if extra else []
                    sp.run(
                        [
                            "cc",
                            *FLAGS,
                            "-std=c11",
                            *args,
                            "-fdump-tree-vect-details=details",
                            "-S",
                            "-x",
                            "c",
                            "-",
                            "-o",
                            "work.s",
                        ],
                        cwd=work,
                        input=code.encode(),
                        check=True,
                        timeout=90,
                    )
                    dump = (Path(work) / "details").read_text().split(";; Function batch (")[-1]
                    asm = (
                        (Path(work) / "work.s").read_text().split("\nbatch:\n")[1].split(".size")[0]
                    )
                    limit = "number of versioning for alias run-time tests exceeds" in dump
                    ops = set(re.findall(r"\b(vp(?:add|mul|and|sub|sr|sl)\w+)", asm))
                    print(
                        task,
                        key,
                        "32" if extra else "default",
                        "limit" if limit else "-",
                        dump.count("LOOP VECTORIZED"),
                        ",".join(sorted(ops)) or "-",
                    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--diagnostics" in sys.argv:
        diagnostics()
    elif "--verdict" in sys.argv:
        from versus_c.pipeline.verdict import report

        report(suite(), HERE / "aliasing", "joined", "both", 0.50, controls=("clock", "clang"))
    else:
        suite().cli(HERE / "aliasing")
