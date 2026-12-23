"""Participant terminal. Use a symlink per temporary log directory."""

import json
from pathlib import Path
import random
import sys
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "indent"))
import edit  # noqa: E402
import play  # noqa: E402
import tasks  # noqa: E402

PROMPT = "Ты независимый участник задачи по программированию. Работай только через functions.exec с tools.exec_command, выводи result.output. Сначала выполни ровно python3 -S {terminal} NN show. Затем сдай решение через python3 -S {terminal} NN send с heredoc в stdin. Только если терминал разрешит повтор, сдай исправленное решение ещё раз этой же командой. Не читай и не меняй другие файлы, не используй иные команды или агентов. Заверши ответом «Готово»."
RULE = (
    "Верни одну или несколько замен. Заголовок @L,D,N на отдельной строке, "
    "затем N новых строк. С L-й строки исходника удали D строк и вставь новые. "
    "Строки от 1, замены по возрастанию без пересечений."
)
OLD = "Верни целиком функцию с той же сигнатурой без пояснений и Markdown."


def seats():
    rng = random.Random(231223)
    result = {}
    for rep in (1, 2):
        names = list(tasks.FUNCTIONS)
        rng.shuffle(names)
        for task in names:
            options = ["full", "edit", "numbered"]
            rng.shuffle(options)
            for style in options:
                result[f"{len(result) + 1:02}"] = (rep, task, style)
    return result


def display(s, style):
    if style == "numbered":
        return "".join(f"{i}|{row}" for i, row in enumerate(s.splitlines(True), 1))
    return s


def screen(task, style):
    rule = (
        OLD
        if style == "full"
        else RULE + " Сохрани сигнатуру, без пояснений и Markdown."
    )
    if style == "numbered":
        rule += " Номера и | не копируй."
    prefix = tasks.HEADER.replace(OLD, rule).replace(
        "Оформление свободное.", "Сохрани отступы по четыре пробела."
    )
    return (
        prefix
        + "\n\n"
        + tasks.CHANGE[task]
        + "\n\n"
        + display(tasks.FUNCTIONS[task], style)
    )


def restore(task, style, body):
    if style == "full":
        return body
    s = tasks.FUNCTIONS[task]
    return edit.apply(s, s, body)


def respond(seat, round_no, body):
    _, task, style = seats()[seat]
    if not round_no:
        return screen(task, style), True
    try:
        source = restore(task, style, body)
    except ValueError as e:
        error = "Формат: " + str(e)
    else:
        error = play.check(task, source)
    retry = bool(error) and round_no == 1
    return (error or "Открытые тесты прошли.") + (
        " Разрешён повтор относительно исходного текста.\n" if retry else " Конец.\n"
    ), retry


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    seat, command = sys.argv[1:]
    log = Path(sys.argv[0]).absolute().parent / (seat + ".jsonl")
    rows = log.read_text().splitlines() if log.exists() else []
    assert seat in seats() and command == ("send" if rows else "show")
    assert not rows or json.loads(rows[-1])["more"]
    body = sys.stdin.read() if rows else ""
    start = monotonic_ns()
    report, more = respond(seat, len(rows), body)
    with log.open("a") as out:
        row = dict(
            command=command,
            body=body,
            report=report,
            more=more,
            start=start,
            end=monotonic_ns(),
        )
        print(json.dumps(row, ensure_ascii=False), file=out)
    print(report, end="")


if __name__ == "__main__":
    main()
