"""Record one body per task as plain text. This program never runs the submission."""
import json

from edit_cases import BASE, case, schedule
from play import issue, main, prompt

RULES = """Исправь текущую версию цен на Nova, заменив тело одной функции. Только именованные выходы red blue gold grey имеют требования, на всех x от 0 до 2047. Путь до правки показывает достижимость. Для чтения тел команда show имя [имя ...] до шести вызовов. Сдай fix имя 'тело' без внешних фигурных скобок или fix skip. Разделитель строк внутри тела |. Пример fix demo 'if x == 4 { return 7 }|return x + 1'. Параметр x и результат имеют тип usize. Ответ один без обратной связи. Далее card для второй задачи."""


def card(pair, task, enabled):
    old, _, spec, _, _ = case(pair, task)
    reports = json.loads((BASE / "reports.json").read_text())
    return prompt(old, spec, RULES, reports[str(pair)+task][int(enabled)])


def allowed(words, old):
    if words == ["fix", "skip"]:
        return True
    if len(words) < 3 or words[1] not in old:
        return False
    body = " ".join(words[2:])
    return bool(body) and body.isprintable() and len(body) <= 512


def answer(seat, log, words, wide=False):
    return issue(schedule()[seat], log, words, case, card, allowed)


if __name__ == "__main__":
    main(answer=answer)
