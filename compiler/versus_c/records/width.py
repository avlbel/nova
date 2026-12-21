"""Cross the arithmetic width on the nine failing placements and a Clang control."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.linked import (
    Linked,
    layout,
    within,
    Study,
    HERE,
    Case,
    TAGS,
    GAPS,
    ORDERS,
    compare,
    recover,
    driver,
    match,
    disassembly,
    shape,
    digest,
    band,
)

ROOT = HERE / "width"
MODES = ("c", "wide", "direct", "forward")
LINKS = {"cwdf": MODES, "fdwc": MODES[::-1]}
PAIRS = ("cc", "ff", "cd", "cf", "wd", "wf", "df")


class Width(Linked):
    links = LINKS
    contrasts = PAIRS
    archive = "layout"

    def reference(self):
        return Study(self.cases, self.seed, self.rounds, layout.DRIVER.read_bytes())

    def extra_checks(self):
        ends = (0, 1, 191, 192, 193, 2**32 - 1, 2**32, 2**32 + 1, 2**63, 2**64 - 1)
        data = [(65535, 255, 15)] + [(k, k, k) for k in ends]
        return [layout.batch(data, n, True) for n in (0, 1, 5, 10, 11)]

    def report(self, root):
        blocks, peak = recover(self, root)
        controls = []
        for tool in ("gcc", "clang"):
            for link in LINKS:
                for tag in TAGS:
                    for gap in GAPS:
                        measurements = {}
                        for a, b in PAIRS:
                            data = [
                                blocks[
                                    "page_edit",
                                    tool,
                                    f"1024-{tag}-{o}",
                                    link + a + gap,
                                    link + b + gap,
                                ]
                                for o in ORDERS
                            ]
                            q, sub = compare(data)
                            measurements[a + b] = q
                            if a == b:
                                controls.extend(q)
                            gain = max(q) <= 0.80 and max(sub) < 1
                            print(
                                "pair",
                                tool,
                                link,
                                tag,
                                gap,
                                a + b,
                                band(q),
                                band(sub),
                                max(q) <= 1.1 and peak <= 32768,
                                gain,
                            )
                        print(
                            "result",
                            tool,
                            link,
                            tag,
                            gap,
                            *(
                                max(measurements[k]) <= 1.1 and peak <= 32768
                                for k in ("cd", "wd", "cf", "wf", "df")
                            ),
                        )
        print("self", band(controls))


def suite():
    data = within.suite().cases["page_edit"]
    raw = layout.kernels(True)
    kernels = {k: raw[k] for k in MODES}
    pairs = tuple(
        (link + a + g, link + b + g) for link in LINKS for g in GAPS for a, b in PAIRS
    )
    case = Case(kernels, data.samples, pairs, data.verify)
    registry = (HERE / "linked_driver.c").read_text()
    registry = registry.replace("shared", "wide").replace("case 's'", "case 'w'")
    registry = registry.replace(
        "direct_prepare;", "direct_prepare,forward_prepare;"
    ).replace("direct_batch;", "direct_batch,forward_batch;")
    registry = registry.replace(
        "default: abort();",
        "case 'f': return (Kernel){forward_prepare,forward_batch};\n        default: abort();",
    )
    return Width({"page_edit": case}, 201271, 32, driver(registry))


def machine(study):
    with tempfile.TemporaryDirectory() as work:
        paths, _ = study.prepare(Path(work))
        for (case, tool, link), exe in paths.items():
            for mode in MODES:
                body = disassembly(exe, mode + "_batch")
                ops = shape(body.replace(mode + "_", ""))
                print(
                    "kernel",
                    case,
                    tool,
                    link,
                    mode,
                    digest("\n".join(ops).encode())[:16],
                    len(ops),
                )
                for op in ops:
                    if "mul" in op or "div" in op or "shr" in op or "psrl" in op:
                        print(op)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    study = suite()
    if "--match" in sys.argv:
        match(study, ROOT)
    elif "--verdict" in sys.argv:
        study.report(ROOT)
    elif "--machine" in sys.argv:
        machine(study)
    else:
        study.cli(ROOT)
