"""Participant-facing material. The functions below implement the old rules."""

import random
import re

BASE = "6531e3007c3df670c9c16cc9fccdf79807fb9e1d"
PROMPT = """Ты независимый участник задачи по программированию. Работай только через functions.exec с tools.exec_command, выводи result.output. Сначала выполни ровно python3 -S {terminal} NN show. Затем сдай полную функцию через python3 -S {terminal} NN send с heredoc в stdin. Только если терминал разрешит повтор, сдай исправленную функцию ещё раз этой же командой. Не читай и не меняй другие файлы, не используй иные команды или агентов. Заверши ответом «Готово»."""
HEADER = """Измени функцию на Nova 0.1. Верни целиком функцию с той же сигнатурой без пояснений и Markdown. Оформление свободное. Можно использовать скалярные usize и bool, let (неизменяемое), var, if/else, while, break, continue, &&, ||, !, сравнения и арифметику + - * / %. По одному оператору на строку, без точки с запятой. Вызовы и внешние функции запрещены. Старайся сохранить скорость ручного C. Проверь мысленно границы.

На входе n от 0 до 5, pack от 0 до 8^n-1 и флаг live. В pack ровно n восьмеричных цифр с учётом нулей. Обход от младшей к старшей. Выполни изменение ниже, во всех остальных ситуациях сохрани прежнее поведение. Открытые проверки неполны."""

CHANGE = {
    "A": """Цифра 6 при открытом проходе теперь закрывает его сразу после начисления очков. В закрытом состоянии шестёрка, которая открывает проход, по-прежнему не даёт очков. Дополнительно при закрытом проходе цифра 4 теперь отнимает одно очко, только если очки есть, и не открывает проход.""",
    "B": """Поменяй обработку сбоя 7. В активном режиме при непустой серии он завершает серию как раньше, но теперь оставляет режим активным и добавляет ещё 2 к сумме за серию длины от двух. В активном режиме с пустой серией и в неактивном режиме сбой ведёт себя как прежде. При завершении серии по иной причине бонуса нет.""",
    "C": """При активной скидке цифра 3 сразу после принятого товара теперь означает возврат вместо обычной покупки. Вычти только последнюю фактически начисленную стоимость товара и очисти память о товаре. Цифра 3 без запомненного товара остаётся обычным товаром. Любая команда управления (0 или 7) очищает эту память. Цифра 6 при активной скидке по-прежнему пропускается и сохраняет память. Другие покупки заменяют память.""",
    "D": """Если режим строгий и уже есть отложенная цифра, при новой цифре 1…5, меньшей отложенной, теперь отбрасывай только отложенную, а новую откладывай. Дополнительно команда 6 в строгом режиме при наличии отложенной цифры теперь засчитывает её один раз и выходит из строгого режима без сброса суммы. Все остальные правила, в том числе поведение 6 без отложенной цифры и завершение потока, сохрани.""",
}

FUNCTIONS = {
    "A": """fn apply(pack: usize, n: usize, live: bool) -> usize {
    var open = live
    var score: usize = 0
    var i: usize = 0
    var data = pack
    while i < n {
        let d = data % 8
        data = data / 8
        i = i + 1
        if d == 0 {
            open = false
        } else {
            if open {
                if d >= 5 {
                    score = score + 3
                    if d == 7 {
                        open = false
                    }
                } else {
                    score = score + 1
                }
            } else {
                if d >= 5 {
                    open = true
                }
            }
        }
    }
    return score
}
""",
    "B": """fn apply(pack: usize, n: usize, live: bool) -> usize {
    var active = live
    var run: usize = 0
    var sum: usize = 0
    var data = pack
    var i: usize = 0
    while i < n {
        let d = data % 8
        data = data / 8
        i = i + 1
        if active {
            if d == 7 {
                active = false
                if run > 0 {
                    sum = sum + run
                    run = 0
                }
            } else {
                if d == 0 {
                    sum = sum + run
                    run = 0
                } else {
                    run = run + 1
                }
            }
        } else {
            if d == 1 {
                active = true
            }
        }
    }
    return sum + run
}
""",
    "C": """fn apply(pack: usize, n: usize, live: bool) -> usize {
    var sale = live
    var total: usize = 0
    var i: usize = 0
    var data = pack
    while i < n {
        let d = data % 8
        data = data / 8
        i = i + 1
        if d == 7 {
            sale = true
        } else {
            if d == 0 {
                sale = false
            } else {
                if sale {
                    if d == 6 { continue }
                    if d > 2 {
                        total = total + (d - 2)
                    } else {
                        total = total + 1
                    }
                } else {
                    total = total + d
                }
            }
        }
    }
    return total
}
""",
    "D": """fn apply(pack: usize, n: usize, live: bool) -> usize {
    var strict = live
    var pending: usize = 0
    var total: usize = 0
    var i: usize = 0
    var data = pack
    while i < n {
        let d = data % 8
        data = data / 8
        i = i + 1
        if d == 0 {
            pending = 0
        } else {
            if d >= 6 {
                if d == 6 {
                    total = 0
                    pending = 0
                } else {
                    strict = !strict
                }
            } else {
                if pending > 0 {
                    if strict {
                        total = total + pending + d
                    } else {
                        total = total + d
                    }
                    pending = 0
                } else {
                    pending = d
                }
            }
        }
    }
    if !strict { return total + pending }
    return total
}
""",
}


def layout(text, style):
    def replace(m):
        n = len(m[0])
        if style == "flat":
            return " "
        if style == "zero":
            return ""
        return {"four": "    ", "two": "  ", "one": " ", "tab": "\t"}[style] * (
            n // 4
        ) + " " * (n % 4)

    return re.sub("^ +", replace, text, flags=re.M)


def seats():
    rng = random.Random(2312026)
    places = {}
    for rep in (1, 2):
        tasks = list(FUNCTIONS)
        rng.shuffle(tasks)
        for task in tasks:
            options = ["four", "one", "zero"]
            rng.shuffle(options)
            for style in options:
                places[f"{len(places) + 1:02}"] = (rep, task, style)
    return places


def screen(seat):
    _, task, style = seats()[seat]
    return HEADER + "\n\n" + CHANGE[task] + "\n\n" + layout(FUNCTIONS[task], style)
