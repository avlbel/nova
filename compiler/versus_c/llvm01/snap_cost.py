from functools import partial
from snap_time import MODES, TASKS, maker, descriptor
from loop_cost import main, schedule

if __name__ == "__main__":
    main(
        TASKS,
        MODES,
        "snap",
        "snap_cost.csv",
        maker,
        partial(schedule, TASKS, MODES, 201320, 32),
        descriptor.lower,
    )
