"""Check the direct emitter against frozen Capture, C output and CLI reports."""

import argparse
from pathlib import Path
import tempfile

from project_audit import audit, Error, optimize
from capturepass import generate
from audit import validate
from ir_project_check import emit_flags, OPTIONS
import capture


def integrated(text, path=None):
    if path:
        path.write_text(text)
    try:
        comp, _ = optimize(text, compact=True, project=True)
    except Error as exc:
        if path:
            validate(path, True, True, exc, None, None, fusion="project")
        raise
    before, selected = generate(text)
    code = comp.build(True)
    assert code == before.build(True)
    if path:
        validate(path, True, True, None, comp, code, fusion="project")
    plans = {}
    for key, row in comp.trace.items():
        assert row["fused"] == (key in selected)
        if not row["fused"]:
            assert row.get("deferred") or row["projection"]["reason"]
            continue
        plan = plans[key] = row["projection"]
        previous = selected[key]
        for field in ("store", "limit", "records", "suffix"):
            assert plan[field] == previous[field]
        for old, new in zip(previous["reads"], plan["reads"], strict=True):
            assert all(old[k] == new[k] for k in old)
            assert (new["output"], ">=", plan["records"]) in plan["lengths"]
    return comp, plans


class Kernel(capture.Kernel):
    def generate(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "input.nova"
            path.write_text(self.text)
            code = emit_flags(path, OPTIONS["project"])
        bridge = (
            capture.extra.bridge
            if self.case in capture.extra.COLUMNS
            else capture.bench.bridge
        )
        data = code + bridge(self.case)
        assert data == super().generate()
        return data


def match():
    study = capture.suite()
    for case in study.cases.values():
        src = case.kernels["capture"]
        case.kernels["capture"] = Kernel(src.text, src.mode, src.case)
    capture.project.match(study, capture.HERE / "capture")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", action="store_true")
    parser.add_argument("--match", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "task.nova" if args.cli else None
        audit(lambda text: integrated(text, path))
    if args.match:
        match()
