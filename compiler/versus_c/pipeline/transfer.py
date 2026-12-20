"""An unchanged-source trial and a held comparison on the previously specified edits."""

from functools import partial
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from trials.repair.native import invoke
from versus_c.pipeline.aliasing import BOTH
from versus_c.pipeline.auto import Auto
from versus_c.pipeline.edits import edited, reference, revised
from versus_c.pipeline.inputs import orders, outputs, pack, probes
from versus_c.pipeline.joined import different_lengths, PEERS
from versus_c.pipeline.measure import (
    Case,
    Study,
    HERE,
    TASKS,
    Kernel,
    source,
    manual,
    peer,
)
from versus_c.pipeline.proofs import typed, annotate_stock
from versus_c.pipeline.reuse import Reuse, Cached


class Automatic(Kernel):
    def generate(self):
        return Auto(self.text).build(True) + BOTH


def tail_cases(task, top):
    yield from different_lengths(task, top)
    if task == "stock":
        # A legal caller can pass a longer initialized record array. In the
        # harness the unused tail contains this marker, outside 0..12285.
        sentinel = 0xACED1234
        for n in (1, 2, 17, 257):
            for m in {0, n // 2, n - 1}:
                rows = [(0, 0, 0)] * n
                writes = {3 * n: n}
                for i in range(n):
                    value = 0 if i < m else sentinel
                    if i < m:
                        writes[i] = value
                    writes[n + i] = -(-value // 24)
                    writes[2 * n + i] = (-value) % 24
                yield "P", rows, (n, n, n, m, n, n), writes, ""
                # The tail now contains SIZE_MAX. Its first projection traps
                # before the simultaneous error indexing the left output.
                prefix = {k * n + i: 0 for k in (0, 1) for i in range(m)}
                yield "T", rows, (n, m, 0, m, n, n), prefix, "6:13: Nova trap: overflow"
                if m:
                    # An earlier short output prevents reaching that tail.
                    yield (
                        "T",
                        rows,
                        (n, 0, 0, m, n, n),
                        dict.fromkeys(range(m), 0),
                        "23:9: Nova trap: index out of range",
                    )


def check(task, changed, exe, kernel):
    for rows in probes(task):
        fn = revised if changed else outputs
        assert invoke(exe, pack(rows))[0] == fn(task, rows), (task, changed, kernel.mode, len(rows))


def wrong_edits(sanitize):
    from versus_c.pipeline.edits import cases
    from versus_c.residue.kernels import build

    with tempfile.TemporaryDirectory() as work:
        for task in TASKS:
            rows = cases(task)
            n = len(rows)
            key = Automatic(edited(task, True), "auto")
            for tool in ("gcc", "clang"):
                root = Path(work) / (task + tool)
                build(root, tool, key, sanitize)
                errors = 0
                for i in range(0, n, 8192):
                    block = rows[i : i + 8192]
                    got = invoke(root / "app", pack(block))[0]
                    target = revised(task, block)
                    assert got == revised(task, block, True)
                    assert got[: 2 * len(block)] == target[: 2 * len(block)]
                    errors += sum(a != b for a, b in zip(got, target, strict=True))
                assert errors == {"clock": 84960, "blend": 65503, "stock": 9837}[task]
                print(task, tool, n, errors)


def suite():
    cases = {}
    for changed in (False, True):
        for task in TASKS:
            text = edited(task) if changed else source(task)
            field = annotate_stock(text) if task == "stock" else text
            apps = {
                "c": Kernel(reference(task) if changed else manual(task), "c"),
                "base": Kernel(text, "base"),
                "typed": Cached(field, "typed"),
                "auto": Automatic(text, "auto"),
            }
            pairs = (("c", "c"), ("c", "auto"), ("base", "auto"), ("typed", "auto"))
            if not changed:
                apps["cpp"] = Kernel(manual(task, cpp=True), "cpp")
                for mode in PEERS[1:]:
                    apps[mode] = Kernel(peer(task, mode), mode)
                pairs += tuple(("c", m) for m in PEERS)
            fn = revised if changed else outputs
            samples = {
                order: (pack(rows), fn(task, rows), 4096)
                for order, rows in orders(task, 201216 + changed).items()
            }
            key = task + ("_edit" if changed else "")
            cases[key] = Case(apps, samples, pairs, partial(check, task, changed))
    return Study(cases, 201216, 40)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--validate" in sys.argv:
        from versus_c.pipeline.validate import cli

        sys.argv.remove("--validate")
        cli({"base": Compiler, "auto": Auto}, source, cases=tail_cases)
    elif "--wrong" in sys.argv:
        wrong_edits("--sanitize" in sys.argv)
    elif "--verdict" in sys.argv:
        from versus_c.pipeline.verdict import report

        study = suite()
        report(study, HERE / "transfer", "typed", "auto", 1.10, controls=study.cases)
    elif "--budget" in sys.argv:
        from versus_c.pipeline.budget import cli

        sys.argv.remove("--budget")
        cli(
            "auto_price",
            {"reuse": (Reuse, typed), "base": (Compiler, source), "auto": (Auto, source)},
            201218,
        )
    else:
        suite().cli(HERE / "transfer")
