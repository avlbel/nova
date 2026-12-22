"""Audit the same modules across the Store × IR matrix and optional CLI."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ir01 import optimize
from nova01 import Compiler, Error
from versus_c.frozen import source as frozen_source
from versus_c.propagate.survey import sources


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def corpus():
    yield from sources()
    for path in sorted((ROOT / "versus_c/propagate").glob("*.nova")):
        yield str(path.relative_to(ROOT)), path.read_text()


def digest(text):
    return sha256(text.encode()).hexdigest()


def build(src, compact, ir):
    if ir:
        compiler, _ = optimize(src, compact=compact)
    else:
        compiler = Compiler(src, compact=compact)
    return compiler, compiler.build(library=True)


def validate(path, compact, ir, error, c, code, *, fusion=None, count=False,
             prove_sum=False, reserve=None, split=False):
    cmd = [sys.executable, "-S", str(ROOT / "nova01.py"), str(path), "--library"]
    if ir:
        cmd.append("--opt-ir")
    if not compact:
        cmd.append("--no-compact")
    if count:
        cmd.append("--ir-count")
    if prove_sum:
        cmd.append("--ir-sum")
    if reserve:
        cmd.extend(["--ir-reserve", reserve])
    if fusion:
        cmd.extend(["--ir-fusion", fusion])
    if split:
        cmd.append("--ir-split")
    for option in ("--emit-c", "--inspect"):
        run = sp.run([*cmd, option], text=True, capture_output=True, timeout=30)
        if error is not None:
            assert run.returncode == 1 and run.stderr == f"{path}: {error}\n" and not run.stdout, (
                run
            )
            continue
        assert run.returncode == 0 and not run.stderr, run.stderr
        if option == "--emit-c":
            assert run.stdout == code
            continue
        info = json.loads(run.stdout)
        if ir:
            for name, report in info.items():
                summary = report.pop("ir")
                for key in ("index_checks_removed", "overflow_checks_removed", "storage_bits"):
                    assert summary[key] == c.trace[name][key], (name, summary)
                assert ("deferred" in summary) == ("compact_store" in report)
                if count:
                    assert summary["count_sites"] == c.trace[name]["count_sites"]
                else:
                    assert "count_sites" not in summary
                for key, enabled in (("sum_bounds", prove_sum), ("reserve", reserve),
                                     ("split", split)):
                    assert (key in summary) == bool(enabled)
                    if enabled:
                        assert summary[key] == c.trace[name][key], (name, summary)
                if fusion:
                    actual = summary["fusion"]
                    assert actual["mode"] == fusion and actual["applied"] == c.trace[name]["fused"]
                    if "pairs" in actual:
                        assert fusion == "stream" and "deferred" not in summary
                        candidates = [p for p in actual["pairs"] if "keep" not in p]
                        assert len(candidates) == int(actual["applied"])
                        assert all("guards" not in p for p in candidates)
                else:
                    assert "fusion" not in summary
        assert info == json.loads(json.dumps(c.info))


def measure(key, src, cli):
    codes = {}
    failures = []
    programs = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "source.nova"
        if cli:
            path.write_text(src)
        for compact, ir, label in [
            (False, False, "plain"),
            (True, False, "store"),
            (False, True, "ir"),
            (True, True, "both"),
        ]:
            error = c = code = None
            try:
                c, code = build(src, compact, ir)
            except Error as exc:
                error = exc
                failures.append((exc.code, str(exc)))
            else:
                programs[label] = c
                codes[label] = digest(code)
                if cli:
                    for cc in ("cc", "clang"):
                        sp.run(
                            [cc, "-std=c11", "-x", "c", "-fsyntax-only", "-"],
                            input=code,
                            text=True,
                            check=True,
                        )
            if cli:
                validate(path, compact, ir, error, c, code)
    row = {"source": key, "input": digest(src)}
    if failures:
        assert len(failures) == 4 and len(set(failures)) == 1, (key, failures)
        return dict(
            row,
            status=failures[0][0],
            functions=0,
            compact=0,
            pack=0,
            indices=0,
            overflow=0,
            plain="",
            store="",
            ir="",
            both="",
        )
    base, store, ir, both = programs.values()
    assert base.info == ir.info and store.info == both.info, key
    saved = {k for k, v in store.info.items() if "compact_store" in v}
    for k in both.done:
        trace = both.trace[k]
        if k in saved:
            assert trace.get("deferred") == "compact_store"
            assert both.done[k] == store.done[k], (key, k)
        else:
            assert trace == ir.trace[k], (key, k)
        for spelling, metric in [
            ("index_of(", "index_checks_removed"),
            ('"overflow"', "overflow_checks_removed"),
        ]:
            assert store.done[k].count(spelling) - both.done[k].count(spelling) == trace[metric], (
                key,
                k,
            )
    if not saved:
        assert codes["both"] == codes["ir"] and codes["plain"] == codes["store"], key
    traces = both.trace.values()
    return dict(
        row,
        status="ok",
        functions=len(both.done),
        compact=len(saved),
        pack=sum(bool(v["storage_bits"]) for v in traces),
        indices=sum(v["index_checks_removed"] for v in traces),
        overflow=sum(v["overflow_checks_removed"] for v in traces),
        **codes,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", action="store_true")
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    file = args.record or HERE / "audit.csv"
    # Freeze the file list when replaying. Future translation units are
    # not part of this series. A new audit takes all current sources.
    if not args.record:
        with file.open() as f:
            saved = list(csv.DictReader(f))
        sources_by_name = dict(corpus())
        units = [(row["source"], frozen_source(row["source"], sources_by_name)) for row in saved]
    else:
        units = list(corpus())
    rows = [measure(k, s, args.cli) for k, s in units]
    if args.record:
        with file.open("x", newline="") as out:
            w = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    else:
        assert saved == [{k: str(v) for k, v in r.items()} for r in rows]
    print(Counter(r["status"] for r in rows))
    print(
        {
            k: sum(r[k] for r in rows)
            for k in ("functions", "compact", "pack", "indices", "overflow")
        }
    )


if __name__ == "__main__":
    main()
