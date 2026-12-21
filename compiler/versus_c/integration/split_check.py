"""Direct ABI checks of split emission through nova01.py."""

import frame_validate
from ir_check import MODES, emit_flags

HOT = ("--opt-ir", "--ir-fusion", "stream", "--ir-split")
OPTIONS = {
    "base": (),
    "fused": MODES["fused"],
    "split": (*HOT, "--ir-sum", "--ir-count"),
    "split_wide": (*HOT, "--ir-sum", "--ir-count", "--no-ir-pack"),
    "split_only": HOT,
    "split_count": (*HOT, "--ir-count"),
    "split_sum": (*HOT, "--ir-sum"),
}


def generate(path, mode):
    code = emit_flags(path, OPTIONS[mode])
    if mode.startswith("split"):
        assert "return nova_slow_" in code, mode
    return code


if __name__ == "__main__":
    frame_validate.validate(OPTIONS, generate)
