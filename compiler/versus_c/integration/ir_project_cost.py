"""Cold CLI vs warm Python API on the same objects as the Capture series."""

import capture_cost
from ir_project_check import emit_flags, OPTIONS
from project_cost import main, HERE, optimize


def render(text, mode):
    c, _ = optimize(text, compact=True, project=mode == "project")
    return c.build(True).encode()


def cli(path, mode):
    return emit_flags(path, OPTIONS[mode]).encode()


if __name__ == "__main__":
    main(
        HERE / "ir_project_cost",
        render,
        cli,
        seed=201284,
        steps={"render": 5, "cli": 1},
        reference=capture_cost.render,
    )
