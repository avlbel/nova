from functools import partial
from div_time import CHOICES, TASKS, code, Kernel
from loop_cost import main, schedule

if __name__ == "__main__":
    main(
        TASKS,
        CHOICES,
        "div",
        "div_cost.csv",
        lambda task, mode: Kernel(code(task, mode), mode),
        partial(schedule, TASKS, CHOICES, 201307, 32),
        lambda text, mode: Kernel(text, mode).generate(),
    )
