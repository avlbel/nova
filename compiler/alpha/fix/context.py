"""A11.2 editor. The only change to the response is an initial body read."""
import random
import sys
import task

COMMAND = "python3 -BS work/alpha34/context.py"
PROMPT = task.PROMPT.replace(task.COMMAND, COMMAND)
original = task.transition


def seats():
    order = [(s, row) for s, row in task.seats().items() if row[2] != "move"]
    random.Random(31191).shuffle(order)
    return dict(order)


def visible(seat, previous, src, op, edit, root):
    reply = original(seat, previous, src, op, edit, root)
    if op != "start":
        return reply
    raw, answer, done = reply
    _, body, _ = original(seat, [dict(op="start", done=False)], src, "body", "", root)
    assert answer.startswith(task.card(seat)) and body.endswith("\n")
    card = task.card(seat)
    return raw, card.replace(task.COMMAND, COMMAND) + body + answer[len(card):], done


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[1] not in seats():
        raise SystemExit("use assigned seat")
    # Keep the frozen A11 editor and wire format, including its limit counters.
    task.transition = visible
    task.main()
