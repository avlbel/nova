"""Reissue eight ordinary-phase B4 kits before timing the private loan variant."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from series_install import HERE, TAGS, contents

ORDER = ("emit", "check", "prefix.h", "c11.sh", "check-series")


def manifest(path):
    data = contents(path)
    assert set(data) == {"SHA256SUMS", *ORDER}, path
    expected = "".join(f"{data[name][0]}  {name}\n" for name in ORDER)
    assert (path / "SHA256SUMS").read_bytes() == expected.encode(), path
    assert {k for k, (_, exe) in data.items() if exe} == {"emit", "check", "check-series"}
    return {k: v[0] for k, v in data.items()}


def build_all(plain, shrink, root, jobs, reuse):
    known = json.loads((HERE / "array-install/matrix.json").read_text())
    lines = (HERE / "loan-action/kits.txt").read_text().splitlines(keepends=True)
    records = []
    for mode, source in ((True, shrink), (False, plain)):
        target = root / ("B" if mode else "B-plain")
        if not reuse:
            target.mkdir()
        for tag in TAGS:
            flags = (["--array-shrink"] if mode else []) + ["--with-series"]
            [reference] = [row for row in known if row["tag"] == tag and row["options"] == flags]
            a, b = source / tag, target / tag
            known_a = manifest(a)
            assert known_a["emit"] == reference["emit"]
            assert known_a["SHA256SUMS"] == reference["manifest"]
            records.append((tag, mode, flags, a, b, known_a))

    def issue(args):
        tag, mode, flags, a, b, known_a = args
        profile, cc = tag.split("-")
        if not reuse:
            p = sp.run(["bash", "build_b4.sh", "--profile", profile, "--cc", cc, *flags,
                        "--seed", a / "emit", b], cwd=stage, capture_output=True, timeout=360)
            assert (p.returncode, p.stdout, p.stderr) == (0, b"", b""), (tag, mode, p)
        known_b = manifest(b)
        for key in ("prefix.h", "c11.sh"):
            assert known_a[key] == known_b[key]
        if tag == "owner-gcc":
            for label, path in (("A", a), ("B", b)):
                i = lines.index(label + ("\n" if mode else "-push\n")) + 1
                assert (path / "SHA256SUMS").read_text() == "".join(lines[i:i + len(ORDER)])
        print("kit", tag, mode, known_b["SHA256SUMS"], file=sys.stderr, flush=True)
        return dict(tag=tag, shrink=mode, a=known_a, b=known_b)

    with TemporaryDirectory() as work:
        stage = Path(work) / "trial" / "bootstrap"
        if not reuse:
            sp.run(["bash", "stage_loan.sh", stage.parent], cwd=HERE, check=True, timeout=30)
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            result = list(pool.map(issue, records))
    return records, result


def audit(args):
    tag, mode, _, a, b, _ = args
    reports = {}
    for script, extra, path in (
        ("loan_front.py", ["--array-shrink"] if mode else [],
         "loan-action/" + ("front.txt" if mode else "front-push.txt")),
        ("loan_order_oracle.py", [] if mode else ["--without-shrink"],
         "loan-order-shrink.txt" if mode else "loan-order-classic.txt"),
    ):
        p = sp.run([sys.executable, "-BS", script, a, b, *extra], cwd=HERE,
                   capture_output=True, timeout=420)
        assert not p.returncode and not p.stderr, (tag, mode, script, p)
        assert p.stdout == (HERE / path).read_bytes(), (tag, mode, script, p.stdout)
        reports[script] = sha256(p.stdout).hexdigest()
        print("verified", tag, mode, script, reports[script], file=sys.stderr, flush=True)
    return reports


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("plain", type=Path)
    p.add_argument("shrink", type=Path)
    p.add_argument("out", type=Path, help="existing directory for new B and B-plain subdirectories")
    p.add_argument("--jobs", type=int, choices=(1, 2), default=1)
    p.add_argument("--reuse", action="store_true", help="repeat checks on already built kits")
    opt = p.parse_args()
    if not __debug__:
        p.error("use Python without -O")
    entries, results = build_all(opt.plain.resolve(), opt.shrink.resolve(),
                                 opt.out.resolve(), opt.jobs, opt.reuse)
    with ThreadPoolExecutor(max_workers=opt.jobs) as workers:
        for record, reports in zip(results, workers.map(audit, entries), strict=True):
            record["reports"] = reports
    print(json.dumps(results, indent=2, sort_keys=True))
