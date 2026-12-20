"""Cross the stream flag with the counter proof on the exact archived inputs."""

from dataclasses import dataclass
from pathlib import Path
import sys
import tempfile

import keys
from count_validate import emit
from fusion import match, ratios, read, band, sizes
from mixed import HERE, Case, Study

SIZES = (31, 8191, 1000000)
PAIRS = (
    ("c", "c"),
    ("stream_count", "stream_count"),
    ("both", "stream"),
    ("both", "both_count"),
    ("stream", "stream_count"),
    ("both_count", "stream_count"),
    ("base", "stream_count"),
    ("c", "stream_count"),
    ("two", "stream_count"),
    ("c", "both_count"),
    ("c", "stream"),
)


@dataclass(frozen=True)
class Count:
    text: str
    mode: str
    bridge: str = keys.BRIDGE

    def generate(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "task.nova"
            path.write_text(self.text)
            return emit(path, self.mode) + self.bridge


def suite():
    cases = {}
    for name, case in keys.suite().cases.items():
        apps = {k: case.kernels[k] for k in ("c", "two", "base", "both", "stream")}
        for mode in ("stream_count", "both_count"):
            apps[mode] = Count(apps["both"].text, mode)
        samples = {
            k: v for k, v in case.samples.items() if int(k.split("-")[0]) in SIZES
        }
        cases[name] = Case(apps, samples, PAIRS, case.verify)
    return Study(cases, 201252, 32, keys.DRIVER)


def report(study, root):
    sizes(root)
    groups = study.replay(root)
    old = HERE / "keys"
    old_inputs = read(old / "inputs.csv")
    assert all(r in old_inputs for r in read(root / "inputs.csv"))
    archived = {(r["case"], r["tool"], r["mode"]): r for r in read(old / "builds.csv")}
    same = 0
    for row in read(root / "builds.csv"):
        key = row["case"], row["tool"], row["mode"]
        if key in archived:
            assert all(
                row[k] == archived[key][k]
                for k in ("source", "payload", "binary", "assembly")
            ), key
            same += 1
    print(
        "pairs",
        sum(map(len, groups.values())),
        "identical",
        same,
        "peak KiB",
        max(max(r[3:]) for g in groups.values() for r in g),
    )
    controls = []
    total = passed = 0
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n in SIZES:
                results = {}
                failed = []
                for a, b in PAIRS:
                    entries = [
                        groups[case, tool, f"{n}-{tag}", a, b] for tag in keys.ORDERS
                    ]
                    q = [ratios(g) for g in entries]
                    values = [r[0] for r in q]
                    results[a, b] = q
                    if a == b:
                        controls.extend(values)
                    if a in ("base", "c", "two") and b == "stream_count":
                        if (
                            max(values) > 1.10
                            or max(row[4] for g in entries for row in g) > 32768
                        ):
                            failed.append(a)
                    if "--details" in sys.argv:
                        print(
                            "pair",
                            case,
                            tool,
                            n,
                            a,
                            b,
                            band(values),
                            *(round((r[0] - 1) * 100, 2) for r in q),
                            band(q[0][1:]),
                        )
                gain = results["stream", "stream_count"][0]
                against = results["both_count", "stream_count"][0]
                primary = gain[0] <= 0.8 and max(gain[1:]) < 1 and against[0] <= 1.1
                print(
                    "full",
                    case,
                    tool,
                    n,
                    ",".join(failed) or "OK",
                    "original",
                    primary,
                    "gain",
                    round(100 * (gain[0] - 1), 2),
                    "vs proved separate",
                    round(100 * (against[0] - 1), 2),
                )
                total += 1
                passed += not failed
    print("passed", passed, total, "controls", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "counts"
    if "--verdict" in sys.argv:
        report(suite(), root)
    elif "--match" in sys.argv:
        match(suite(), root)
    else:
        suite().cli(root)
