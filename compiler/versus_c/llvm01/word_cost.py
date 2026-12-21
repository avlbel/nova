"""Warm object generation. All three input densities share one module."""

from functools import partial
from word_time import MODES, maker, record_word
from loop_cost import main, schedule


if __name__ == "__main__":
    # loop_cost verifies that each task has an exact object reference.
    # Densities exercise identical source. Schedule the first only.
    tasks = ("low", "half", "high")
    main(
        tasks,
        MODES,
        "word_speed",
        "word_cost.csv",
        maker,
        partial(schedule, ("low",), MODES, 201395, 64),
        record_word.lower,
    )
