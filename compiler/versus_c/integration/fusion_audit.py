"""Audit opt-in fusion on the frozen CLI corpus and on difficult loop pairs."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import subprocess as sp
import tempfile

from audit import HERE, Error, corpus, digest, optimize, validate
from mixed import SOURCE
from test_irfusion01 import RANGE
from versus_c.frozen import source as frozen_source
from versus_c.ir_fusion.cases import cases, rejected

CHOICES = {"lookup": {"fuse_lookup": True}, "stream": {"stream": True}}


def units():
    with (HERE / "audit.csv").open() as f:
        available = dict(corpus())
        for row in csv.DictReader(f):
            text = frozen_source(row["source"], available)
            assert digest(text) == row["input"]
            yield row["source"], text
    yield "+mixed", SOURCE
    yield "+contract", RANGE
    for kind, entries in [("valid", cases()), ("mutations", rejected())]:
        for name, text in entries:
            yield f"+{kind}/{name}", text


def measure(name, text, compact, cli):
    row = dict(source=name, compact=int(compact), input=digest(text))
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "probe.nova"
        path.write_text(text)
        error = None
        try:
            base = optimize(text, compact=compact)[0]
            row["base"] = digest(base.build(True))
            row["status"] = "ok"
        except Error as exc:
            error = exc
            row.update(base="", status=exc.code)
        for key, opts in CHOICES.items():
            code = compiler = None
            try:
                compiler, graphs = optimize(text, compact=compact, **opts)
            except Error as exc:
                assert error and (error.code, str(error)) == (exc.code, str(exc))
                row.update({key: "", key + "_fused": ""})
            else:
                assert error is None and base.info == compiler.info
                code = compiler.build(True)
                applied = []
                for fn, trace in compiler.trace.items():
                    body = compiler.done[fn]
                    if trace["fused"]:
                        assert "forwarded=" in body and ".stack->capacity" in body
                        assert "compact_store" not in compiler.info[fn]
                        applied.append(fn)
                    else:
                        assert body == base.done[fn], (key, name, fn)
                    if key == "stream" and graphs[fn].flow is not None:
                        assert bool(graphs[fn].pipeline) == trace["fused"]
                if not applied:
                    assert digest(code) == row["base"]
                row.update({key: digest(code), key + "_fused": " ".join(applied)})
                if cli:
                    for cc in ("cc", "clang"):
                        sp.run(
                            [cc, "-std=c11", "-x", "c", "-fsyntax-only", "-"],
                            input=code,
                            text=True,
                            check=True,
                        )
            if cli:
                validate(path, compact, True, error, compiler, code, fusion=key)
    return row


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cli", action="store_true")
    p.add_argument("--record", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    rows = [
        measure(name, text, compact, args.cli)
        for name, text in units()
        for compact in (False, True)
    ]
    if args.record:
        with args.record.open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with (HERE / "fusion_audit.csv").open() as f:
            assert list(csv.DictReader(f)) == [
                {k: str(v) for k, v in row.items()} for row in rows
            ]
    print(Counter(r["status"] for r in rows))
    for extra in (False, True):
        for compact in (False, True):
            group = [
                r
                for r in rows
                if r["source"].startswith("+") == extra and r["compact"] == compact
            ]
            print(
                "extra",
                extra,
                "compact",
                compact,
                "units",
                len(group),
                {k: sum(len(r[k + "_fused"].split()) for r in group) for k in CHOICES},
            )
