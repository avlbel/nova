"""Visible messages for the installed Alpha compiler experiment."""
import json
from pathlib import Path
import random
import subprocess as sp
import sys
import time

ROOT = Path(__file__).resolve().parent
COMMAND = "python3 -BS work/alpha31/send.py"
PROMPT = "Независимый участник опыта №XX. Доступен только терминал задания. В /workspace выполни через exec_command команду python3 -BS work/alpha31/send.py XX read и следуй ответу. Никаких иных действий, файлов, агентов или источников. В финале одно слово «готово»."
TASKS = {
    "S": "Замени каждую максимальную серию байтов из множества {9,32} одним байтом 32. "
         "Это касается и начала, и конца потока. Остальные байты сохрани.",
    "U": "Иди слева направо. Пары байтов 92 110, 92 116 и 92 92 замени на 10, 9 и 92 соответственно. "
         "Любую другую пару с первым 92 сохрани целиком. Сохрани одиночный 92 на конце потока "
         "и все прочие байты. Повторно результат не обрабатывай.",
    "N": "Сосчитай все позиции, где соседние байты равны. Учитывай перекрытия. "
         "Например, для трёх одинаковых байтов ответ 2. Напечатай только число "
         "в десятичной записи ASCII без ведущих нулей и один LF. Для пустого ввода ответ 0.",
}
RULES = """Напиши целиком одну программу на Nova для установленной команды nova-stream.
Вход — единая последовательность произвольных байтов 0..255, возможно пустая.
Общая длина помещается в usize. Границы блоков не являются данными.
Драйвер вызывает start один раз, feed на непустых блоках до 4096 байтов,
finish на чистом EOF. Возвращай из feed новое состояние, из finish 0.
В каждом вызове out изначально пуст, вмещает 65536 байтов и выводится целиком.
Три сигнатуры как в образце. Поля State выбирай сам из usize, i32, bool.
Нет main. Для целых доступны + - * / % и сравнения. Присваивание отдельной
строкой. Допустимы дополнительные функции. Пример показывает синтаксис."""


def seats():
    order = [(name, rep, mode) for name in TASKS for rep in range(1, 4)
             for mode in ("example", "card")]
    random.Random(31101).shuffle(order)
    return {f"{i:02}": row for i, row in enumerate(order, 1)}


def command(seat, source=None):
    if source is None:
        return f"{COMMAND} {seat} read"
    return f"{COMMAND} {seat} put <<'NOVA'\n{source}NOVA"


def card(seat, folder):
    task, _, mode = seats()[seat]
    texts = [folder / "card.nova"] if mode == "card" else [
        folder / "kit/examples/wc.nova", folder / "kit/examples/crlf.nova"]
    syntax = "\n".join(f.read_text(encoding="utf-8") for f in texts)
    return (TASKS[task] + "\n" + RULES + "\n" + syntax + "\n"
            "Только одна команда для сдачи целого исходника, замени многоточие.\n"
            + command(seat, "...\n") + "\n"
            "При успехе немедленно закончи. При отказе исправь и повтори эту команду "
            "с полным исходником. Всего не более трёх сдач. Другие команды запрещены.\n")


def reply(seat, src, index, root):
    check = root / "kit/bin/nova-stream"
    result = sp.run([check, "--check", "-"], input=src.encode("utf-8"), capture_output=True, timeout=30)
    assert result.returncode in (0, 2) and not result.stdout
    if not result.returncode:
        assert not result.stderr
        return "Принято. Заверши.\n"
    json.loads(result.stderr)
    return result.stderr.decode() + ("Исправь и повтори.\n" if index < 3 else "Лимит. Заверши.\n")


def main():
    before = time.monotonic_ns()
    _, seat, action = sys.argv
    assert seat in seats()
    path = ROOT / "logs" / (seat + ".jsonl")
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    if not rows:
        assert action == "read"
        source = None
        answer = card(seat, ROOT)
    else:
        assert action == "put" and len(rows) <= 3 and not rows[-1]["answer"].endswith("Заверши.\n")
        source = sys.stdin.buffer.read().decode("utf-8")
        assert source.endswith("\n") and "\nNOVA\n" not in source
        answer = reply(seat, source, len(rows), ROOT)
    row = dict(seat=seat, index=len(rows), source=source, answer=answer,
               start=before, end=time.monotonic_ns())
    with path.open("a", encoding="utf-8") as f:
        print(json.dumps(row, ensure_ascii=False), file=f)
    print(answer, end="")


if __name__ == "__main__":
    main()
