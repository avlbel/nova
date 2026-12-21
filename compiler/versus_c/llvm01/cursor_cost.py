"""Warm object generation. All three input densities share one module."""

from functools import partial
from cursor_time import MODES, maker, cursor
from loop_cost import main, schedule


if __name__ == "__main__":
    # loop_cost verifies that each task has an exact object reference.
    # Densities exercise identical source. Schedule the first only.
    tasks = ("low", "half", "high")
    main(
        tasks,
        MODES,
        "cursor_speed",
        "cursor_cost.csv",
        maker,
        partial(schedule, ("low",), MODES, 201393, 32),
        cursor.lower,
    )
