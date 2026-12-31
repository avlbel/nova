"""Post-trial decomposition. Removing read costs is not a new experiment."""
import tiktoken

from prices import joined
from task import MODES, PROMPT, ROOT, card
from prepare import source, goal


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    codec = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(codec.encode(s))
    for file in ("task.py", "prepare.py", "truth.py"):
        print(file, tokens((ROOT / file).read_text()))
    print("invitation", tokens(PROMPT.replace("XX", "01")), "final", tokens("готово"))
    data = list(joined())
    for task in ("N", "W"):
        group = [r for r in data if r["task"] == task]
        cards = {tokens(card(r["seat"])) for r in group}
        assert len(cards) == 1
        print(task, "source", tokens(source(task).decode()), "repaired", tokens(goal(task).decode()),
              "card", next(iter(cards)))
    print("group mode total read_cost without_reads_per_success")
    for task in ("N", "W", "all"):
        for mode in MODES:
            group = [r for r in data if r["mode"] == mode and task in ("all", r["task"])]
            total = sum(r["incoming"] + r["outgoing"] for r in group)
            n = sum(r["final_ok"] for r in group)
            cost = sum(a+b for row in group for op, a, b in row["calls"] if op in ("all", "body"))
            print(task, mode, total, cost, f"{(total-cost)/n:.2f}" if n else "-")
