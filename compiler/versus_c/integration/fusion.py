"""CLI-only checked forwarding on the first mixed module."""

from dataclasses import dataclass
import os
from pathlib import Path
from statistics import median
import sys
import tempfile

import mixed
from fusion_validate import generate
from versus_c.calls.measure import read
from versus_c.pipeline.report import band, ratios, sizes
from versus_c.records.extent import match
from versus_c.residue.series import Case, Study

BASE = ("c", "two", "base", "both")
PAIRS = (
    (("c", "c"), ("both", "both"))
    + tuple((k, "stream") for k in (*BASE, "lookup", "stream_wide"))
    + tuple(("c", k) for k in (*mixed.PEERS, "both", "base"))
)


@dataclass(frozen=True)
class Nova:
    text: str
    mode: str
    bridge: str

    def generate(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "app.nova"
            path.write_text(self.text)
            return generate(path, self.mode) + self.bridge


def suite():
    apps = mixed.apps()
    modes = ("base", "both", "lookup", "stream", "stream_wide", "stream_plain")
    keep = {k: apps[k] for k in ("c", "two", *mixed.PEERS)}
    keep.update({k: Nova(mixed.SOURCE, k, mixed.BRIDGE) for k in modes})
    pairs = PAIRS + (("stream_plain", "stream"), ("c", "two"))
    return Study(
        {"mixed": Case(keep, mixed.samples(), pairs, mixed.verify)}, 201249, 40
    )


def verdict(study, root, keys, orders, twin):
    sizes(root)
    groups = study.replay(root)
    builds = {(r["case"], r["tool"], r["mode"]): r for r in read(root / "builds.csv")}
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(r[3:]) for g in groups.values() for r in g),
    )
    passed = improved = noisy = total = 0
    controls = []
    for case, config in study.cases.items():
        for tool in ("gcc", "clang"):
            a, b = (builds[case, tool, k] for k in twin)
            print(
                "same",
                case,
                tool,
                *twin,
                *(a[k] == b[k] for k in ("payload", "binary", "assembly")),
            )
            for n in keys:
                total += 1
                failed = set()
                sub = []
                samples = {}
                unusual = False
                for a, b in config.pairs:
                    entries = [groups[case, tool, f"{n}-{tag}", a, b] for tag in orders]
                    rows = [ratios(g) for g in entries]
                    q = [r[0] for r in rows]
                    parts = [v for r in rows for v in r[1:]]
                    if a == b:
                        controls.extend(q)
                        unusual |= min(q) < 0.90 or max(q) > 1.10
                    if a in BASE and b == "stream":
                        if (
                            max(q) > 1.10
                            or max(row[4] for g in entries for row in g) > 32768
                        ):
                            failed.add(a)
                        if a == "both":
                            gain = max(q) <= 0.90 and max(parts) < 1
                            sub.extend([band(q), band(parts)])
                    if a == "c":
                        count = config.samples[f"{n}-{orders[0]}"][2]
                        samples[b] = round(
                            median(row[1] for row in entries[0]) / count / 1000, 4
                        )
                    if "--details" in sys.argv:
                        print(
                            "pair",
                            case,
                            tool,
                            n,
                            a,
                            b,
                            band(q),
                            band(parts),
                            "first",
                            band(q[:1]),
                            band(rows[0][1:]),
                            "peaks",
                            *(
                                max(row[i] for g in entries for row in g)
                                for i in (3, 4)
                            ),
                        )
                assert sub
                passed += not failed
                improved += gain
                noisy += unusual
                print(
                    "full",
                    case,
                    tool,
                    n,
                    ",".join(sorted(failed)) or "OK",
                    "gain",
                    gain,
                    "noisy",
                    unusual,
                    "vs both",
                    *sub,
                )
                print("us", case, tool, n, orders[0], samples)
    print(
        "controls",
        band(controls),
        "passed",
        passed,
        "gains",
        improved,
        "noisy",
        noisy,
        "of",
        total,
    )


def cli(study, root, keys, orders, twin):
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    if "--verdict" in sys.argv:
        verdict(study, root, keys, orders, twin)
    elif "--match" in sys.argv:
        match(study, root)
    else:
        study.cli(root)


if __name__ == "__main__":
    cli(
        suite(),
        mixed.HERE / "fusion",
        mixed.KEYS,
        ("shuffle", "repeat", "grouped"),
        ("lookup", "stream"),
    )
