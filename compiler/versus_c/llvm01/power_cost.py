from functools import partial
from power_time import MODES, TASKS, maker, power
from loop_cost import main, schedule

if __name__ == "__main__":
    main(
        TASKS,
        MODES,
        "power",
        "power_cost.csv",
        maker,
        partial(schedule, TASKS, MODES, 201314, 32),
        power.lower,
    )
