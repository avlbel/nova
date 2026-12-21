from functools import partial
from acc_time import CHOICES, TASKS, code, Kernel
from loop_cost import main, schedule

if __name__ == "__main__":
    main(
        TASKS,
        CHOICES,
        "acc",
        "acc_cost.csv",
        lambda task, mode: Kernel(code(task, mode), mode),
        partial(schedule, TASKS, CHOICES, 201304, 32),
        lambda text, mode: Kernel(text, mode).generate(),
    )
