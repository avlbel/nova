"""Before and after the pilot, verify task admission and both response paths."""

import desk
from desk import edit, tasks
import oracle

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    edit.controls()
    for k, (rep, task, style) in desk.seats().items():
        print(k, rep, task, style)
        original = tasks.FUNCTIONS[task]
        assert desk.respond(k, 0, "")[0].endswith(desk.display(original, style))
        if rep != 1:
            continue
        _, target, _ = oracle.examples(task, original)
        good = target if style == "full" else edit.encode(original, target, False)[0]
        bad = original if style == "full" else "@0,0,1\nx\n"
        assert desk.restore(task, style, good) == target
        assert desk.respond(k, 1, bad)[1]
        assert not desk.respond(k, 2, bad)[1]
        assert (
            desk.respond(k, 1, good)
            == desk.respond(k, 2, good)
            == ("Открытые тесты прошли. Конец.\n", False)
        )
