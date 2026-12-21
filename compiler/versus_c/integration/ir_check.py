"""Direct ABI checks of reductions through the public CLI."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile

import reduce_validate
import view_validate
from mixed import ROOT

COMMON = ("--opt-ir", "--ir-count")
SUM = (*COMMON, "--ir-sum")
MODES = {
    "base": (),
    "both_count": COMMON,
    "stream_count": (*COMMON, "--ir-fusion", "stream"),
    "sum": SUM,
    "joint": (*SUM, "--ir-reserve", "plain"),
    "view": (*SUM, "--ir-reserve", "view"),
    "fused": (*SUM, "--ir-fusion", "stream"),
    "pre": (*COMMON, "--ir-reserve", "plain"),
    "view_wide": (*SUM, "--ir-reserve", "view", "--no-ir-pack"),
    "fused_wide": (*SUM, "--ir-fusion", "stream", "--no-ir-pack"),
    "independent": ("--opt-ir", "--ir-sum", "--ir-reserve", "view", "--no-compact"),
}


def emit(path, mode):
    return emit_flags(path, MODES[mode])


def emit_flags(path, flags):
    return sp.check_output(
        [
            sys.executable,
            "-S",
            ROOT / "nova01.py",
            "--library",
            "--emit-c",
            *flags,
            path,
        ],
        text=True,
        timeout=30,
    )


def generate(text, mode):
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "task.nova"
        path.write_text(text)
        return emit(path, mode)


if __name__ == "__main__":
    reduce_validate.validate(MODES, emit)
    view_validate.main(
        MODES,
        emit,
        module=view_validate.MODULE,
        harness=view_validate.harness,
        errors=view_validate.ERRORS,
    )
