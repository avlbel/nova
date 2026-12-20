"""Audit CLI and API agreement with and without a single selected producer."""

from collections import Counter
import csv
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from fusion_audit import units, optimize, validate, HERE, Error, digest
from test_ircount01 import TALLY, FILTER, SIMPLE
from versus_c.count.proof import generate


def check_copies(before, after, sites, fused):
    """For the selected increment require removal in every emitted copy."""
    assert len(set(sites)) == len(sites)
    lines = before.splitlines(keepends=True)
    for site in sites:
        suffix = f',"overflow","{site}");'
        copies = [
            i
            for i, line in enumerate(lines)
            if line.startswith("check(") and line.rstrip().endswith(suffix)
        ]
        assert len(copies) == 1 + int(fused) and suffix not in after, (site, copies)
        for i in copies:
            lines[i] = "\n" if lines[i].endswith("\n") else ""
    assert "".join(lines) == after


def audit(cli):
    rows = []
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "probe.nova"
        for name, text in [
            *units(),
            ("+tally", TALLY),
            ("+filter", FILTER),
            ("+simple", SIMPLE),
        ]:
            if cli:
                path.write_text(text)
            for stream in (False, True):
                row = dict(source=name, input=digest(text), stream=int(stream))
                compiler = code = error = None
                try:
                    base = optimize(text, compact=True, stream=stream)[0]
                except Error as exc:
                    error = exc
                    try:
                        optimize(text, compact=True, stream=stream, prove_count=True)
                    except Error as second:
                        assert (exc.code, str(exc)) == (second.code, str(second))
                    else:
                        raise AssertionError("unexpected accepted source")
                    row.update(status=exc.code, sites="", output="")
                else:
                    compiler, graphs = optimize(
                        text, compact=True, stream=stream, prove_count=True
                    )
                    assert base.info == compiler.info
                    code = compiler.build(True)
                    selected = []
                    for fn, t in compiler.trace.items():
                        sites = t["count_sites"]
                        selected.extend(f"{fn}@{v}" for v in sites)
                        assert t["fused"] == base.trace[fn]["fused"]
                        assert t["overflow_checks_removed"] == base.trace[fn][
                            "overflow_checks_removed"
                        ] + len(sites)
                        check_copies(
                            base.done[fn], compiler.done[fn], sites, t["fused"]
                        )
                        if not sites:
                            assert base.done[fn] == compiler.done[fn]
                        else:
                            assert all(
                                s
                                in [
                                    v.site
                                    for v in graphs[fn].ops
                                    if v.proof == "conditional count"
                                ]
                                for s in sites
                            )
                    if not selected:
                        assert code == base.build(True)
                    elif not any(
                        "compact_store" in entry for entry in compiler.info.values()
                    ):
                        old, sites = generate(text, stream=stream)
                        assert old == code and selected == [
                            f"{k}@{pos}" for k, pos in sites
                        ]
                    row.update(
                        status="ok", sites=" ".join(selected), output=digest(code)
                    )
                    if cli:
                        for cc in ("cc", "clang"):
                            sp.run(
                                [cc, "-std=c11", "-fsyntax-only", "-x", "c", "-"],
                                input=code,
                                text=True,
                                check=True,
                            )
                if cli:
                    validate(
                        path,
                        True,
                        True,
                        error,
                        compiler,
                        code,
                        fusion="stream" if stream else None,
                        count=True,
                    )
                rows.append(row)
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    rows = audit("--cli" in sys.argv)
    if "--record" in sys.argv:
        with Path(sys.argv[sys.argv.index("--record") + 1]).open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with (HERE / "count_audit.csv").open() as f:
            assert list(csv.DictReader(f)) == [
                {k: str(v) for k, v in row.items()} for row in rows
            ]
    print(Counter(r["status"] for r in rows))
    print([(r["source"], r["stream"], r["sites"]) for r in rows if r["sites"]])
