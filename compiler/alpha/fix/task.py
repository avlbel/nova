"""A11. Single-seat editor. No client program is ever executed by the editor."""
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent
COMMAND = "python3 -BS work/alpha33/task.py"
PROMPT = ("Независимый участник опыта №XX. Доступен только терминал задания. "
          "В /workspace выполни через exec_command команду python3 -BS work/alpha33/task.py XX start "
          "и следуй ответу. Никаких иных действий, файлов, агентов или источников. "
          "Анонимный технический протокол и решения сохраняются в Nova. В финале одно слово «готово».")
QUESTIONS = {"W": "Утилита считает строки, слова и байты.",
             "N": "Утилита считает равные соседние пары байтов с перекрытием."}
MODES = ("body", "move", "hint")


def digest(buf):
    return sha256(buf).hexdigest()


def seats():
    order = [(task, i, mode) for task in QUESTIONS for i in range(1, 7) for mode in MODES]
    random.Random(31171).shuffle(order)
    return {f"{i:02}": row for i, row in enumerate(order, 1)}


def command(seat, op, edit=""):
    suffix = " <<'EDIT'\n" + edit + "EDIT" if op == "put" else ""
    return f"{COMMAND} {seat} {op}{suffix}"


def card(seat):
    task, _, _ = seats()[seat]
    return (QUESTIONS[task] + " Исправь отказ проверки в Nova. Разрешено только восстановить "
            "недостающие повторные займы. Передача исключительной ссылки по имени перемещает её. "
            "Повторный заём пишется &mut p с одним пробелом. Все прочие байты сохрани. "
            "Если есть checked=true, вся предложенная копия принята профилем. "
            "Индексы байтов от нуля, вставки перед указанными байтами.\n"
            f"Разрешены только команды {COMMAND} {seat} с одним действием. "
            "body показывает последнюю функцию и её смещение, all — весь файл. "
            "Читать необязательно, максимум три чтения. Для правки передай JSON "
            '["старый текст","новый текст"] (заменить все точные совпадения) или '
            '[[позиции],"текст"] (вставить одновременно) в таком виде\n' +
            command(seat, "put", "JSON\n") +
            "\nДо трёх правок текущего текста, каждая сразу проверяется. После приёмки заверши.\n")


def apply(src, edit):
    try:
        pair = json.loads(edit)
        if not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[1], str):
            return None
        old, text = pair[0], pair[1].encode()
        if isinstance(old, str) and old and old.encode() in src:
            return src.replace(old.encode(), text)
        if (isinstance(old, list) and old and
                all(type(p) is int and 0 <= p <= len(src) for p in old) and
                len(set(old)) == len(old)):
            for position in sorted(old, reverse=True):
                src = src[:position] + text + src[position:]
            src.decode("utf-8")
            return src
    except (ValueError, RecursionError):
        pass
    return None


def inspect(src, mode, root):
    with TemporaryDirectory() as work:
        (Path(work) / "unit.nova").write_bytes(src)
        args, refused = {
            "body": ([root / "stream/bin/nova-stream", "--check"], 2),
            "move": ([root / "cli/bin/nova", "--stream", "--check", "--diagnostics=json"], 1),
            "hint": ([root / "stream/bin/nova-suggest"], 2),
        }[mode]
        p = sp.run([*args, "unit.nova"], cwd=work, capture_output=True, timeout=30)
        assert not p.stdout
        if p.returncode == 0:
            assert not p.stderr
            return ""
        assert p.returncode == refused and json.loads(p.stderr)["code"]
        return p.stderr.decode()


def transition(seat, previous, src, op, edit, root):
    _, _, mode = seats()[seat]
    reads = sum(row["op"] in ("body", "all") for row in previous)
    count = sum(row["op"] == "put" for row in previous)
    assert bool(previous) == (op != "start")
    assert not previous or not previous[-1]["done"]
    if op in ("body", "all"):
        assert reads < 3 and not edit
        offset = src.rfind(b"fn finish") if op == "body" else 0
        if offset < 0:
            return src, "Функция finish не найдена.\n", False
        return src, f"С байта {offset}\n" + src[offset:].decode(), False
    if op == "start":
        assert not edit
        err = inspect(src, mode, root)
        assert err
        return src, card(seat) + err, False
    assert op == "put" and count < 3
    new = apply(src, edit)
    if new is None or len(new) > 131072:
        err = "Правка не применена.\n"
    else:
        src = new
        err = inspect(src, mode, root)
        if not err:
            return src, "Принято. Заверши.\n", True
    if count == 2:
        return src, err + "Заверши.\n", True
    return src, err + "Исправь и повтори.\n", False


def main():
    before = time.monotonic_ns()
    _, seat, op = sys.argv
    task, _, _ = seats()[seat]
    path = ROOT / "logs" / (seat + ".jsonl")
    previous = [json.loads(s) for s in path.read_text().splitlines()] if path.exists() else []
    src = previous[-1]["text"].encode() if previous else (ROOT / (task + ".nova")).read_bytes()
    edit = sys.stdin.read() if op == "put" else ""
    new, answer, done = transition(seat, previous, src, op, edit, ROOT)
    row = dict(seat=seat, index=len(previous), text=new.decode(), op=op, edit=edit,
               answer=answer, done=done, start=before, end=time.monotonic_ns())
    with path.open("a", encoding="utf-8") as log:
        print(json.dumps(row, ensure_ascii=False), file=log)
    print(answer, end="")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
