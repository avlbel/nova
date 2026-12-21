"""Apply the predeclared build cost protocol to the captured views."""

import project_cost
from capturepass import generate


def render(text, mode):
    if mode == "ir":
        return project_cost.render(text, mode)
    return generate(text)[0].build(True).encode()


if __name__ == "__main__":
    project_cost.main(
        project_cost.HERE / "capture_cost", render, seed=201283, reference=render
    )
