"""Preserve frame state and error order across the split fallback."""

import frame_validate
from frame_split import split, force, direct

MODES = ("fused", "force", "split", "split_wide", "direct", "split_direct")


def generate(path, mode):
    if mode in ("fused", "direct"):
        code = frame_validate.generate(path, "fused")
    else:
        text = path.read_text()
        if mode == "force":
            code, changed = force(text)
        else:
            code, changed = split(text, pack=not mode.endswith("_wide"))
        assert changed
    return direct(code) if mode in ("direct", "split_direct") else code


if __name__ == "__main__":
    frame_validate.validate(MODES, generate)
