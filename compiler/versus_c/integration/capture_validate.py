"""Cross-ABI probe of the staged length and input pointer variant."""

from project_validate import main
from capturepass import generate


def emit(text, count):
    c, plans = generate(text)
    assert len(plans) == 1 and len(next(iter(plans.values()))["reads"]) == count
    return c.build(True)


if __name__ == "__main__":
    main(emit)
