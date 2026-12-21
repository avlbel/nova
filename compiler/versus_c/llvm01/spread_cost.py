from functools import partial
from spread import CHOICES, TASKS, maker
from loop_cost import main, schedule

if __name__ == "__main__":
    # Bind task explicitly by its full source for the generic cost harness.
    paths = {maker(t, "fast").text: maker(t, "fast").lowerer for t in TASKS}
    from versus_c.llvm01.borrow import lower

    def generate(text, mode):
        if mode == "llvm":
            return lower(text, library=True)
        return paths[text](text)

    main(
        TASKS,
        CHOICES,
        "spread",
        "spread_cost.csv",
        maker,
        partial(schedule, TASKS, CHOICES, 201311, 32),
        generate,
    )
