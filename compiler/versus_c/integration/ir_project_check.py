"""Exercise the actual CLI against the original projection ABI fixtures."""

from pathlib import Path
import tempfile

import project_validate
from capturepass import generate
from ir_check import emit_flags

OPTIONS = {"ir": ("--opt-ir",), "project": ("--opt-ir", "--ir-fusion", "project")}


def emit(text, count):
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "task.nova"
        path.write_text(text)
        code = emit_flags(path, OPTIONS["project"])
    c, plans = generate(text)
    assert len(plans) == 1 and len(next(iter(plans.values()))["reads"]) == count
    assert code == c.build(True)
    return code


if __name__ == "__main__":
    project_validate.main(emit)
